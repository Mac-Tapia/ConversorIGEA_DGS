#!/usr/bin/env python
"""Ciclo común de aprendizaje (spec 050): congelar, ejecutar, ver el estado, cancelar y revertir.

Las etapas son las de ``tools/reentrenar_modelos.py``, pero leen las copias de la instantánea y no
el búfer ni el dataset vivos: así todas las familias aprenden de lo mismo.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))


def _raiz_defecto() -> Path:
    from convertersmartgrid.aplicacion.asistente import almacen
    return almacen.ruta('aprendizaje')             # 065:RF-28


def _pares(valores: list[str], que: str) -> dict[str, str]:
    salida = {}
    for v in valores or ():
        clave, sep, valor = v.partition('=')
        if not sep or not clave or not valor:
            raise SystemExit(f'{que} debe ser nombre=valor: {v}')
        salida[clave] = valor
    return salida


def _versiones() -> dict[str, str]:
    """Revisión del código y catálogo de modelos: un ciclo con otro código es otro ciclo."""
    rev = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=REPO, capture_output=True, text=True, check=False)
    catalogo = REPO / 'docs' / 'candados' / 'MODELOS_IA_LOCK.json'
    return {'codigo': rev.stdout.strip() or 'sin-git',
            'catalogo_modelos': hashlib.sha256(catalogo.read_bytes()).hexdigest() if catalogo.is_file() else 'ausente'}


def _contexto(texto: str):
    ruta = Path(texto)
    if ruta.is_file():
        from convertersmartgrid.aplicacion.aprendizaje_continuo import (
            ESQUEMA_CONTEXTO_CICLO, ESQUEMA_CONTEXTO_DOCUMENTAL, ESQUEMA_CONTEXTO_MIXTO)
        dato = json.loads(ruta.read_text(encoding='utf-8'))
        if isinstance(dato, dict) and dato.get('schema') in (
                ESQUEMA_CONTEXTO_CICLO, ESQUEMA_CONTEXTO_DOCUMENTAL, ESQUEMA_CONTEXTO_MIXTO):
            return dato
        from convertersmartgrid.aplicacion.experimentos import cargar_experimento
        return cargar_experimento(ruta).contexto
    return texto


def _etapas(instantanea: dict, familias: list[str], args, run_dir: Path) -> list:
    """Las etapas de ``reentrenar_modelos``, con las rutas de la instantánea congelada."""
    from convertersmartgrid.aplicacion.aprendizaje_continuo import preparar_fuentes, ruta_de
    from convertersmartgrid.adaptadores.productores_aprendizaje import ProductoresReales
    preparar_fuentes(instantanea, familias, parametros={
        'zona_horaria': getattr(args, 'zona_horaria', None),
        'cadencia_min': getattr(args, 'cadencia_min', None),
        'horizontes': getattr(args, 'horizontes', None)},
        destino=run_dir.parent / 'preparacion.json', productores=ProductoresReales())
    spec = importlib.util.spec_from_file_location('reentrenar_modelos', REPO / 'tools' / 'reentrenar_modelos.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def copia(nombre):
        return ruta_de(instantanea, nombre) if nombre in instantanea['archivos'] else None
    ns = SimpleNamespace(
        dataset=copia('dataset'), vocabulario=copia('vocabulario'), twin=copia('twin'),
        cabeceras=copia('cabeceras'), llm_dataset=copia('llm_dataset'), semillas=args.semillas,
        zona_horaria=args.zona_horaria, codigos_temporales=None, hojas_temporales=[],
        temporal_desde=None, temporal_hasta=None, ablaciones=False, config=None,
        embedding_model=args.embedding_model, qlora_model=None, qlora_revision=None,
        instantanea=Path(instantanea['ruta']),
        ciclo_comun=True, publicar_individual=False, clase_temporal='cabecera',
        cadencia_temporal=getattr(args, 'cadencia_min', None),
        horizontes_temporales=getattr(args, 'horizontes', None), pares_temporales=[], clientes_temporales=[])
    return [e for e in mod._etapas(ns, run_dir) if e.name in familias]


def _informe_de(orden: list[str], salida: Path) -> tuple[int, dict | None]:
    """Corre la puerta de una familia en su proceso (así reabre el modelo en uno nuevo) y lee su informe."""
    r = subprocess.run(orden, cwd=REPO, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       check=False)
    try:
        return r.returncode, json.loads(salida.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return r.returncode, None


def _examinar_masac(carpeta: Path, _m: dict, preparado: dict) -> dict:
    """050:RF-63, 114:RF-26: la política de Colab en la red real con que se preparó su paquete (``masac_agente.py
    examinar``), frente a la escalera y a NSGA-II; sin instalarla: eso lo decide el registro."""
    origen = Path(str(preparado.get('origen') or ''))
    grafo, parametros = origen / 'grafo.json', origen / 'parametros.json'
    if not grafo.is_file() or not parametros.is_file():
        return {'falta': 'falta la red local (grafo.json y parametros.json) con que se preparó el paquete'}
    salida = carpeta.with_name(carpeta.name + '.examen.json')
    codigo, r = _informe_de([sys.executable, str(REPO / 'tools' / 'masac_agente.py'), 'examinar', '--modelo',
                             str(carpeta / 'modelo'), '--grafo', str(grafo), '--parametros', str(parametros),
                             '--salida', str(salida)], salida)
    if r is None:
        return {'pasa': False, 'motivos': [f'la puerta de MASAC terminó con el código {codigo} sin informe'],
                'metricas': {}, 'reapertura': {'ok': False, 'returncode': codigo}}
    agente = r.get('agente') or {}
    return {'pasa': r.get('pasa') is True, 'motivos': list(r.get('motivos') or []),
            'metricas': {k: v for k, v in agente.items() if isinstance(v, (int, float)) and not isinstance(v, bool)},
            'reapertura': {'ok': codigo in (0, 4), 'returncode': codigo}}


def _examinar_pinn(carpeta: Path, _m: dict, _preparado: dict) -> dict:
    """050:RF-66, 113:RF-61: la puerta de la PINN registra en 043 desde su herramienta; aquí solo se anota.

    113:RF-107: si la herramienta no llegó a examinar (la GPU de otro, sin GPU, un conjunto activo o un fallo sin
    decisión), el candidato queda pendiente y se examina en el ciclo siguiente. Hasta el 06-12 salía «RECHAZADO» sin
    motivos y su marca lo apartaba para siempre."""
    salida = carpeta.with_name(carpeta.name + '.examen.json')
    codigo, r = _informe_de([sys.executable, str(REPO / 'tools' / 'digital_twin_entrenar.py'), '--examinar-colab',
                             str(carpeta), '--output-json', str(salida)], salida)
    if r is None:
        return {'reintentar': f'la puerta de la PINN terminó con el código {codigo} sin informe'}
    if not r.get('status') and not r.get('promovido') and (r.get('sin_gpu') or r.get('error') or codigo != 0):
        return {'reintentar': str(r.get('motivo') or r.get('error') or f'la puerta terminó con el código {codigo}')}
    return {'registrado': {'status': r.get('status') or ('PROMOVIDO' if r.get('promovido') else 'RECHAZADO'),
                           'promovido': bool(r.get('promovido')), 'candidate_id': r.get('candidate_id'),
                           'motivo': r.get('motivo'), 'fallos': r.get('fallos')}}


def _examinar_interprete(carpeta: Path, _m: dict, preparado: dict) -> dict:
    """050:RF-66, 113:RF-20: la puerta del intérprete con el corpus entero que se quedó aquí al preparar el paquete."""
    origen = Path(str(preparado.get('origen') or ''))
    try:
        corpus = json.loads((origen.parent / 'preparar.json').read_text(encoding='utf-8')).get('corpus_completo')
    except (OSError, ValueError):
        corpus = None
    if not corpus or not Path(corpus).exists():
        return {'falta': 'falta el corpus completo de este equipo con que se preparó el paquete del intérprete'}
    salida = carpeta.with_name(carpeta.name + '.examen.json')
    # 113:RF-107: la ejecución de un examen anterior se aparta con su fecha (se conserva como evidencia); dejada en su
    # sitio, la puerta respondía «se conserva una ejecución existente; use otro destino» y el candidato s11 del 06-12
    # quedó bloqueado sin examinarse.
    previo = salida.parent / (salida.stem + '_puerta')
    if previo.exists():
        previo.rename(previo.with_name(f'{previo.name}_{datetime.now():%Y%m%d%H%M%S}'))
    codigo, r = _informe_de([sys.executable, str(REPO / 'tools' / 'asistente_entrenar.py'), '--output-json',
                             str(salida), '--examinar-colab', str(carpeta), '--corpus', str(corpus)], salida)
    return _decision_del_interprete(codigo, r)


def _decision_del_interprete(codigo: int, r: dict | None) -> dict:
    """113:RF-107: la decisión de ``asistente_entrenar.py --examinar-colab``, que la deja dentro de ``ordenes``.

    Hasta el 06-12 se leía en el nivel de arriba: ``puerta_local.json`` decía siempre «RECHAZADO», sin
    ``candidate_id`` ni motivos, y un candidato aprobado se habría activado con el registro diciendo que no."""
    if r is None:
        return {'reintentar': f'la puerta del intérprete terminó con el código {codigo} sin informe'}
    o = r.get('ordenes') if isinstance(r.get('ordenes'), dict) else None
    if o is None:
        return {'reintentar': str(r.get('error') or r.get('reason') or f'la puerta terminó con el código {codigo}')}
    decision = o.get('decision') if isinstance(o.get('decision'), dict) else {}
    return {'registrado': {'status': o.get('status') or decision.get('status')
                           or ('PROMOVIDO' if o.get('promovido') else 'RECHAZADO'),
                           'promovido': bool(o.get('promovido')),
                           'candidate_id': o.get('candidate_id'),
                           'motivo': o.get('motivo') or o.get('error'), 'fallos': list(decision.get('fallos') or [])}}


def _competir_pronostico(carpeta: Path):
    """050:RF-60: los métodos de perfil del pronóstico 089 de un espacio, medidos en la CPU, por clase y magnitud."""
    def competir(espacio: str, rutas: dict):
        from convertersmartgrid.adaptadores import pronostico_demanda as pd_

        if not rutas.get('medidores'):
            raise ValueError('falta el libro de medidores del espacio para leer su cabecera')
        dataset = pd_.armar_dataset(pd_.Fuentes(cabecera=Path(rutas['cabecera']), equivalencia=Path(rutas['medidores'])))
        destino = carpeta / espacio
        huella_dataset = pd_.guardar_dataset(dataset, destino / 'dataset')
        grupos = sorted({(o.clase, o.magnitud) for o in dataset.objetivos if o.curva})
        for clase, magnitud in grupos:
            objetivos = [o for o in dataset.objetivos if o.clase == clase and o.magnitud == magnitud and o.curva]
            comp = {**pd_.backtest_modelos(objetivos, []), 'clase': clase, 'magnitud': magnitud,
                    'huella_dataset': huella_dataset}
            informe = destino / f'competicion_{clase}_{magnitud}.json'
            informe.write_text(json.dumps(comp, ensure_ascii=False, default=str), encoding='utf-8')
            yield {'clase': clase, 'magnitud': magnitud, 'competicion': comp, 'informe': informe}
    return competir


def _vinculados(args) -> int:
    """050:RF-59 a RF-66: la etapa de las familias vinculadas, con las puertas locales de cada familia de Colab."""
    from convertersmartgrid.adaptadores.pronostico_demanda import PUERTA
    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    from convertersmartgrid.aplicacion.entrenamiento_remoto import leer_preparados
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo

    cabeceras = _pares(args.cabecera, '--cabecera')
    medidores = _pares(args.medidores, '--medidores')
    examinadores = {
        'masac_obras': _examinar_masac, 'pinn_gemelo': _examinar_pinn, 'interprete_ordenes': _examinar_interprete,
        # 050:RF-67: la validación cruzada es el mismo intérprete con su corpus en su ``preparar.json``; sin examinador,
        # sus tres candidatos del 06-12 quedaron «bloqueados por datos».
        'interprete_ordenes_cruzada': _examinar_interprete,
        # 089: la mejora fijada de su puerta, la misma con que compitió en Colab.
        'pronostico_demanda': lambda c, m, p: ac.examinar_pronostico_traido(c, m, p,
                                                                            mejora_wape=PUERTA['mejora_wape'])}
    informe = ac.ejecutar_vinculados(
        registro=RegistroModelo(args.registro), episodios=args.episodios, traidos=args.traidos,
        preparados=leer_preparados(args.preparados) if args.preparados else {}, examinadores=examinadores,
        cabeceras={ws: {'cabecera': r, 'medidores': medidores.get(ws)} for ws, r in cabeceras.items()},
        competir=_competir_pronostico(args.salida.parent / f'{args.salida.stem}_pronostico'),
        log=lambda m: print(m, flush=True))
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(json.dumps(informe, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Ciclo común de aprendizaje continuo (spec 050)')
    p.add_argument('--raiz', type=Path, help='Carpeta del aprendizaje; por defecto la del asistente')
    sub = p.add_subparsers(dest='accion', required=True)
    c = sub.add_parser('congelar', help='Copia verificada de las fuentes del ciclo (050:RF-1)')
    c.add_argument('--fuente', action='append', default=[], help='nombre=ruta; repetible')
    c.add_argument('--contexto', required=True, help='Huella SHA-256 del contexto 043, ExperimentoSpec o manifiesto de varios proyectos')
    c.add_argument('--version', action='append', default=[], help='nombre=valor añadido a las versiones')
    e = sub.add_parser('ciclo', help='Congela y ejecuta un ciclo único (050:RF-4); entrena en GPU')
    e.add_argument('--fuente', action='append', default=[])
    e.add_argument('--contexto', required=True)
    e.add_argument('--familias', required=True, help='Separadas por coma, de ORDEN_MODELOS')
    e.add_argument('--politica-hash', required=True, help='Huella de la política de evaluación (044)')
    e.add_argument('--tiempo-s', type=float, required=True)
    e.add_argument('--memoria-gib', type=float, required=True)
    e.add_argument('--sin-gpu', action='store_true')
    e.add_argument('--semillas', default='11,23,37,53,71')
    e.add_argument('--zona-horaria')
    e.add_argument('--cadencia-min', type=int, help='Cadencia declarada de las medidas para la etapa GRU')
    e.add_argument('--horizontes', help='Horizontes temporales en pasos, fijados antes del ciclo')
    e.add_argument('--embedding-model', default='intfloat/multilingual-e5-base')
    e.add_argument('--cancelar-archivo', type=Path, help='Solicitud cooperativa del trabajo de la cola')
    e.add_argument('--solo-preparar', action='store_true', help='Preflight CPU por familia; no crea trabajadores ni toma GPU')
    programado = sub.add_parser('plan', help='Ejecuta solo el plan declarativo explícito de la vigilancia')
    programado.add_argument('--archivo', type=Path, required=True)
    programado.add_argument('--plan-hash', required=True, help='SHA-256 del plan aprobado al encolarlo')
    programado.add_argument('--cancelar-archivo', type=Path)
    programado.add_argument('--solo-preparar', action='store_true', help='Solo preflight CPU del plan')
    sub.add_parser('estado', help='Fases del aprendizaje con versiones y motivos (050:RF-10)')
    k = sub.add_parser('cancelar', help='Cancela un ciclo en curso')
    k.add_argument('--clave', required=True)
    sub.add_parser('revertir', help='Vuelve al conjunto anterior, comprobado por relectura')
    v = sub.add_parser('vinculados', help='Familias vinculadas: episodios de los agentes, pronóstico 089 y puerta '
                                          'local de lo traído de Colab (050:RF-59 a RF-66); sin GPU')
    v.add_argument('--registro', type=Path, required=True, help='Registro común de modelos (043)')
    v.add_argument('--salida', type=Path, required=True, help='Informe JSON de la etapa')
    v.add_argument('--episodios', type=Path, help='Carpeta de los episodios de los agentes de obras (114:RF-45)')
    v.add_argument('--traidos', type=Path, help='Carpeta de los candidatos traídos de Colab')
    v.add_argument('--preparados', type=Path, help='Registro de lo preparado para Colab (preparados.json)')
    v.add_argument('--cabecera', action='append', default=[], help='espacio=ruta de su medición de cabecera; repetible')
    v.add_argument('--medidores', action='append', default=[], help='espacio=ruta de su libro de medidores; repetible')
    args = p.parse_args(argv)
    if args.accion == 'vinculados':
        return _vinculados(args)

    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    if args.accion == 'plan':
        # Antes de leer fuentes o tomar GPU: run_process ya puede cancelar cooperativamente.
        print('Preparando el ciclo conjunto desde su plan explícito.', flush=True)
        try:
            plan = ac.cargar_plan_ciclo(args.archivo)
            if plan['plan_hash'] != args.plan_hash:
                raise ac.CicloBloqueado('el plan cambió después de encolarlo; requiere una solicitud nueva')
            if 'matriz' in plan:
                # 050:RF-33: un plan con matriz se vuelve a validar, huellas incluidas, antes de congelar nada.
                faltan = ac.validar_plan_ciclo(plan)
                if faltan:
                    raise ac.CicloBloqueado('; '.join(faltan))
            orden =['--raiz', plan['raiz'], 'ciclo', '--contexto', plan['contexto'],
                '--familias', ','.join(plan['familias']), '--politica-hash', plan['politica_hash'],
                '--tiempo-s', str(plan['tiempo_s']), '--memoria-gib', str(plan['memoria_gib'])]
            for nombre, ruta in plan['fuentes'].items():
                orden += ['--fuente', f'{nombre}={ruta}']
            for nombre, valor in plan['parametros'].items():
                orden += ['--' + nombre.replace('_', '-'), str(valor)]
            if not plan['usa_gpu']:
                orden += ['--sin-gpu']
            if args.cancelar_archivo:
                orden += ['--cancelar-archivo', str(args.cancelar_archivo)]
            if args.solo_preparar:
                orden += ['--solo-preparar']
        except (OSError, ValueError) as exc:
            ac.registrar_bloqueo(_raiz_defecto(), 'cola', [str(exc)])
            print(json.dumps({'ok': False, 'estado': 'bloqueado', 'motivo': str(exc)}, ensure_ascii=False))
            return 2
        return main(orden)
    raiz = args.raiz or _raiz_defecto()
    try:
        if args.accion in ('congelar', 'ciclo'):
            fuentes = {n: Path(r) for n, r in _pares(args.fuente, '--fuente').items()}
            versiones = {**_versiones(), **_pares(getattr(args, 'version', []), '--version')}
            if args.accion == 'ciclo':
                parametros = {k: getattr(args, k) for k in (
                    'semillas', 'zona_horaria', 'cadencia_min', 'horizontes', 'embedding_model')}
                versiones['parametros_ciclo'] = ac.huella_parametros_ciclo(parametros)
            inst = ac.congelar_instantanea(fuentes, raiz, contexto=_contexto(args.contexto), versiones=versiones)
            if args.accion == 'congelar':
                salida = {'ok': True, 'snapshot_id': inst['snapshot_id'], 'ruta': inst['ruta']}
            else:
                from convertersmartgrid.aplicacion.asistente import almacen
                from convertersmartgrid.aplicacion.model_registry import RegistroModelo
                from convertersmartgrid.aplicacion.training_coordinator import memoria_del_presupuesto
                familias = [f.strip() for f in args.familias.split(',') if f.strip()]
                from convertersmartgrid.adaptadores.productores_aprendizaje import ProductoresReales
                parametros_preflight = {'zona_horaria': args.zona_horaria, 'cadencia_min': args.cadencia_min,
                                        'horizontes': args.horizontes}
                clave = ac.clave_ciclo(inst['snapshot_id'], familias, args.politica_hash)
                preparado = ac.preflight_ciclo(inst, familias, parametros=parametros_preflight,
                    destino=raiz / 'preflight' / f'{clave}.json', productores=ProductoresReales())
                if args.solo_preparar:
                    print(json.dumps(preparado, ensure_ascii=False, indent=2))
                    return 0 if preparado['estado'] == 'preparado' else 2
                listas, omitidas = ac.separar_preflight(preparado)
                if preparado['estado'] != 'preparado' and listas and omitidas:
                    # 050:RF-42: una familia bloqueada no para a las demás. Se anota la omisión (una vez por motivo,
                    # RF-43) y se repite el preflight con las preparadas, porque el contraste conjunto de particiones
                    # solo vale sobre las familias que de verdad entran.
                    ac.registrar_bloqueo(raiz, 'omision', [m for ms in omitidas.values() for m in ms],
                                         solo_si_cambia=True, familias_omitidas=sorted(omitidas))
                    familias = listas
                    clave = ac.clave_ciclo(inst['snapshot_id'], familias, args.politica_hash)
                    preparado = ac.preflight_ciclo(inst, familias, parametros=parametros_preflight,
                        destino=raiz / 'preflight' / f'{clave}.json', productores=ProductoresReales())
                if preparado['estado'] != 'preparado':
                    raise ac.CicloBloqueado('; '.join(preparado['motivos']))
                etapas = _etapas(inst, familias, args, raiz / 'ciclos' / clave / 'etapas')
                faltan = sorted(set(familias) - {e.name for e in etapas})
                if faltan:
                    raise ac.CicloBloqueado(f'familias sin etapa: {faltan}')
                # El mismo registro común en que anotan sus candidatos los trabajadores (043:RF-1).
                registro = RegistroModelo(almacen.ruta('model_registry'))
                salida = ac.ejecutar_ciclo(
                    raiz, inst, etapas, politica_hash=args.politica_hash, registro=registro,
                    presupuesto=ac.Presupuesto(args.tiempo_s, args.memoria_gib, not args.sin_gpu),
                    memoria_libre_gib=memoria_del_presupuesto,
                    cancelado=lambda: bool(args.cancelar_archivo and args.cancelar_archivo.exists()))
        elif args.accion == 'estado':
            salida = ac.estado_aprendizaje(raiz)
        elif args.accion == 'cancelar':
            salida = {'solicitada': ac.cancelar_ciclo(raiz, args.clave)}
        else:
            salida = {'ok': True, 'conjunto': ac.revertir_conjunto(raiz)}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        ac.registrar_bloqueo(raiz, 'preparacion', [str(exc)])
        print(json.dumps({'ok': False, 'estado': 'bloqueado', 'motivo': str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(salida, ensure_ascii=False, indent=2, default=str))
    if salida.get('estado') != 'bloqueado':
        return 0
    # 050:RF-55: con sus etapas corridas, el ciclo evaluó sus datos aunque no promueva nada (la PINN bloqueada por datos
    # y el Transformer rechazado, 04-12 15:53); otro código para que la web los dé por usados y no lo repita con ellos.
    return ac.CICLO_EVALUADO if salida.get('etapas') else 2


if __name__ == '__main__':
    raise SystemExit(main())

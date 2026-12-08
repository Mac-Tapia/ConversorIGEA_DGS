#!/usr/bin/env python
"""Entrena, comprueba y pone en sombra el agente MASAC de obras (spec 114).

Desde el 2026-12-03 (114:RF-55) la web propone las obras con MAPPO-GAT (``tools/madrl_entrenar.py``); MASAC se queda
para comparar en las obras y para las transferencias de 2 o 3 alimentadores (114:RF-59).

Siete órdenes, sin DIgSILENT:

- ``juguete``: entrena MASAC con semilla fija en una red sintética pequeña (un alimentador) y lo compara con el azar,
  con la escalera, con NSGA-II y con la PPO GATv2 de la 074 en la misma red, medidos todos igual (máxima y valle).
- ``comprobar-api``: pasa la prueba ``parallel_api_test`` de PettingZoo al entorno, con las dependencias aparte del
  ``.venv`` (``requirements-madrl.txt``).
- ``sombra``: propone sobre la red de un JSON junto a la escalera, sin aplicar nada, y lo deja en el registro de
  experiencia con su explicación.
- ``entrenar``: entrena la política desde un grafo y sus parámetros en ficheros, en CPU o CUDA, y la deja en una
  carpeta sin ponerla en uso (114:RF-24, RF-25). Es la orden de Colab (113:RF-58): el usuario pidió el 2026-11-28 que
  «el entrenamiento tiene que ser uno solo completo».
- ``examinar``: la puerta local de una política traída de Colab, en la red real del proyecto frente a la escalera y a
  NSGA-II; si pasa y se pide, queda en la carpeta indicada, con la anterior guardada (114:RF-26, RF-27). La web ya no
  usa MASAC para las obras (114:RF-57).
- ``transferencias``: entrena MASAC en las maniobras de transferencia entre 2 o 3 alimentadores (de un sistema, o de
  dos sistemas por su SET) y lo compara con la mejor combinación, recorridas todas (114:RF-59 a RF-62).
- ``estudios``: los pares de alimentadores de una red con una maniobra abierta entre ellos, de un sistema y entre
  sistemas, y la referencia exhaustiva de los primeros, sin entrenar (114:RF-91): de ahí salen los de la T28.

``entrenar`` y ``transferencias`` admiten ``--por-subred``: los pasos de los alimentadores se miden con el flujo de su
subred y la red entera al terminar el episodio (114:RF-41).

Uso:
    python tools/masac_agente.py juguete --semilla 1 --episodios 80 --salida <json> [--modelo-salida <carpeta>]
    python tools/masac_agente.py comprobar-api [--deps <carpeta>]
    python tools/masac_agente.py sombra --grafo <json> --modelo <carpeta> --registro <carpeta> --tension-min 0.95 \
        --tension-max 1.05 --carga-max 100 --banco-mvar 0.3 --costo-banco 10 --costo-maniobra 1 --costo-perdidas-mw 5
    python tools/masac_agente.py entrenar --grafo <json> --parametros <json> --episodios 200 --semilla 11 \
        --dispositivo cuda --salida <json> --modelo-salida <carpeta>
    python tools/masac_agente.py examinar --modelo <carpeta> --grafo <json> --parametros <json> [--instalar <carpeta>]
    python tools/masac_agente.py transferencias --grafo <json> --parametros <json> --alimentadores A B [C] \
        --episodios 200 --semilla 11 [--acciones todas] [--metricas <csv>] [--salida <json>]
    python tools/masac_agente.py estudios --grafo <json> --parametros <json> [--por-clase 1] [--salida <json>]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

#: La red del juguete y sus límites: sintéticos, de ninguna empresa (un alimentador de 10 kV con su SET de 60/10 kV).
JUGUETE = {'sistemas': 1, 'sets': 1, 'alimentadores': 1, 'barras': 7, 'carga_mw': 0.4, 'semilla_red': 7}
LIMITES_JUGUETE = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0, 'banco_mvar': 0.3,
                   'costo_banco': 10.0, 'candidatos': 3, 'max_bancos': 3, 'max_pasos': 4}


def _deps_por_defecto() -> Path:
    return Path(os.environ.get('CSG_MADRL_DEPS') or Path.home() / '.convertersmartgrid' / 'madrl_deps')


def _parametros_juguete(solo_obras: bool):
    from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
    from convertersmartgrid.adaptadores.masac_entorno import ParametrosAgente

    obras = ParametrosObras(**LIMITES_JUGUETE)
    if solo_obras:
        return ParametrosAgente(obras, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, max_tomas=0,
                                max_transferencias=0, max_consignas=0)
    return ParametrosAgente(obras, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, paso_consigna_pu=0.01)


def juguete(args) -> int:
    from convertersmartgrid.adaptadores.madrl_obras import (
        CONTRATO_ACCIONES,
        EntornoObras,
        EntornoPlano,
        control_escalera,
        control_nsga2_sistema,
        zonas_por_alimentador,
    )
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, red_sintetica
    from convertersmartgrid.adaptadores.masac_politica import (
        ConfigMASAC,
        entrenar_masac,
        evaluar_azar,
        evaluar_masac,
        guardar_masac,
    )
    from convertersmartgrid.adaptadores.masac_sombra import medir_obras

    red = {k: v for k, v in JUGUETE.items() if k != 'semilla_red'}
    grafo = red_sintetica(JUGUETE['semilla_red'], **red)
    salida = {'red': JUGUETE, 'limites': LIMITES_JUGUETE, 'semilla': args.semilla, 'episodios': args.episodios,
              'dispositivo': 'cpu'}
    for clave, solo_obras in (('masac', False), ('masac_solo_obras', True)):
        entorno = EntornoAgente(grafo, _parametros_juguete(solo_obras))
        t0 = time.perf_counter()
        agente, curva = entrenar_masac(entorno, ConfigMASAC(episodios=args.episodios, semilla=args.semilla))
        salida[clave] = {**evaluar_masac(entorno, agente), 'segundos': round(time.perf_counter() - t0, 1),
                         'curva': [round(x, 3) for x in curva]}
        salida[f'azar_{clave}'] = evaluar_azar(entorno, args.episodios_azar, args.semilla)
        if clave == 'masac' and args.modelo_salida:
            guardar_masac(args.modelo_salida, agente, red=JUGUETE, limites=LIMITES_JUGUETE, semilla=args.semilla,
                          acciones=CONTRATO_ACCIONES)                      # 114:RF-103
    entorno = EntornoAgente(grafo, _parametros_juguete(False))
    entorno.reset()
    zonas = zonas_por_alimentador(grafo)
    base = EntornoObras(grafo, zonas, entorno.p.obras)
    salida['escalera'] = medir_obras(entorno, base, control_escalera(base))
    base = EntornoObras(grafo, zonas, entorno.p.obras)
    salida['nsga2'] = medir_obras(entorno, base, control_nsga2_sistema(base, semilla=args.semilla))
    try:
        from convertersmartgrid.adaptadores.madrl_politica import Entrenamiento, entrenar_ppo, evaluar_politica
    except ImportError as exc:                                  # la PPO de la 074 pide torch_geometric
        salida['ppo_074'] = {'control': 'ppo_074', 'error': f'falta {exc.name}'}
    else:
        plano = EntornoPlano(EntornoObras(grafo, zonas, entorno.p.obras))
        t0 = time.perf_counter()
        from convertersmartgrid.aplicacion.trabajadores_ml import turno_gpu

        # 043:RF-6: la PPO de la 074 usa CUDA si la hay; entrena con el turno de GPU, como madrl_entrenar.py.
        with turno_gpu('masac_agente'):
            politica, curva = entrenar_ppo(plano, Entrenamiento(iteraciones=args.iteraciones_ppo,
                                                                 semilla=args.semilla))
        r = evaluar_politica(plano, politica)
        salida['ppo_074'] = {**medir_obras(entorno, plano.e, {**r, 'control': 'ppo_074'}),
                             'segundos': round(time.perf_counter() - t0, 1), 'curva': [round(x, 3) for x in curva]}
    for clave in ('azar_masac', 'masac', 'masac_solo_obras', 'escalera', 'nsga2', 'ppo_074'):
        c = salida[clave]
        if 'error' in c:
            print(f'{clave}: {c["error"]}')
            continue
        en_norma = c['en_norma'] if isinstance(c['en_norma'], bool) else f'{c["en_norma"]:.0%} de los episodios'
        retorno = f', retorno {c["retorno"]:.2f}' if 'retorno' in c else ''
        print(f'{clave}: en norma {en_norma}, obras {c["costo"]:.1f}, maniobras {c.get("costo_maniobras", 0.0):.1f}'
              f'{retorno}')
    supera = salida['masac']['retorno'] > salida['azar_masac']['retorno']
    print('MASAC supera al azar' if supera else 'MASAC NO supera al azar')
    salida['masac_supera_al_azar'] = supera
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(json.dumps(salida, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    return 0 if supera else 3


def comprobar_api(args) -> int:
    # Antes de importar el entorno: con PettingZoo en la ruta, el entorno es un ParallelEnv de verdad (114:RF-15).
    sys.path.insert(0, str(args.deps))
    try:
        import pettingzoo
        from pettingzoo.test import parallel_api_test
    except ImportError as exc:
        print(f'ERROR: falta PettingZoo en {args.deps} ({exc.name}); vea requirements-madrl.txt')
        return 2
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, red_sintetica

    entorno = EntornoAgente(red_sintetica(args.semilla, carga_mw=0.6), _parametros_juguete(False))
    if not isinstance(entorno, pettingzoo.ParallelEnv):
        print('ERROR: el entorno no es un ParallelEnv de PettingZoo')
        return 1
    parallel_api_test(entorno, num_cycles=args.ciclos)
    print(f'PettingZoo {pettingzoo.__version__}: {len(entorno.possible_agents)} agentes, API paralela correcta')
    return 0


def estudios(args) -> int:
    """114:RF-91: los estudios de transferencia que admite la red y la referencia de los primeros, sin entrenar."""
    from convertersmartgrid.adaptadores.masac_entorno import parametros_de
    from convertersmartgrid.adaptadores.masac_transferencias import referencias_de_la_red

    grafo = json.loads(args.grafo.read_text(encoding='utf-8'))
    p = parametros_de(json.loads(args.parametros.read_text(encoding='utf-8')))
    r = referencias_de_la_red(grafo, p, por_clase=args.por_clase)
    print(f"{r['estudios']} pares con una maniobra abierta entre ellos: {r['mismo_sistema']} de un mismo sistema y "
          f"{r['entre_sistemas']} entre sistemas.")
    for e in r['elegidos']:
        cabeza = ' y '.join(e['alimentadores']) + (' (mismo sistema)' if e['mismo_sistema'] else ' (entre sistemas)')
        if 'referencia' in e:
            ref = e['referencia']
            print(f"{cabeza}: {ref['combinaciones']} combinaciones; la mejor, en norma {ref['en_norma']}, "
                  f"{len(ref.get('obras') or [])} transferencias, pérdidas {ref['perdidas_mw']:.3f} MW")
        else:
            print(f"{cabeza}: {e['motivo']}")
    if not r['estudios']:
        print('La red no tiene ninguna maniobra abierta entre dos alimentadores: no hay transferencias que estudiar '
              '(una transferencia solo se hace en un interruptor o un seccionador).')
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(json.dumps(r, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    return 0 if any('referencia' in e for e in r['elegidos']) else 2


def sombra(args) -> int:
    from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
    from convertersmartgrid.adaptadores.masac_entorno import ParametrosAgente
    from convertersmartgrid.adaptadores.masac_politica import cargar_masac
    from convertersmartgrid.adaptadores.masac_sombra import RegistroExperiencia, proponer_en_sombra

    grafo = json.loads(args.grafo.read_text(encoding='utf-8'))
    obras = ParametrosObras(args.tension_min, args.tension_max, args.carga_max, args.banco_mvar, args.costo_banco,
                            args.costo_terna_km, args.candidatos, args.max_bancos)
    p = ParametrosAgente(obras, args.costo_maniobra, args.costo_perdidas_mw, args.factor_valle, args.paso_consigna)
    # 114:RF-113: una política entrenada con otras reglas del conversor tampoco propone en sombra; se dice por qué.
    from convertersmartgrid.adaptadores.madrl_obras import motivo_de_reglas
    motivo = motivo_de_reglas(json.loads((args.modelo / 'modelo.json').read_text(encoding='utf-8')), 'La política MASAC')
    if motivo:
        print(f'ERROR: {motivo}')
        return 2
    politica = cargar_masac(args.modelo)
    propuesta = proponer_en_sombra(grafo, p, politica, registro=RegistroExperiencia(args.registro),
                                   protegidos=args.protegido or ())
    for d in propuesta['decisiones']:
        print(f'{d["agente"]}: {d["explicacion"]}')
    print(f'Acierta: {propuesta["acierta"]} (sin aplicar nada; la regla actual es la escalera).')
    if args.salida:
        args.salida.write_text(json.dumps(propuesta, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    return 0


#: 114:RF-31: los hiperparámetros que la orden puede fijar, con el campo de ``ConfigMASAC`` que cambian.
HIPERPARAMETROS = {'tasa_actor': float, 'tasa_critico': float, 'tasa_alfa': float, 'tau': float, 'descuento': float,
                   'ocultas': int, 'lote': int, 'memoria': int, 'actualizaciones_por_paso': int, 'evaluar_cada': int,
                   'entropia_objetivo': float, 'inicio': int, 'recorte_gradiente': float, 'paciencia': int}


def _hiperparametros(args) -> dict:
    return {k: getattr(args, k) for k in HIPERPARAMETROS if getattr(args, k, None) is not None}


def entrenar(args) -> int:
    """114:RF-24, RF-25: la política desde ficheros, sin ponerla en uso; con CUDA, en la GPU y con el turno común."""
    from contextlib import nullcontext
    from dataclasses import asdict

    from convertersmartgrid.adaptadores.madrl_obras import CONTRATO_ACCIONES
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, parametros_de
    from convertersmartgrid.adaptadores.masac_politica import ConfigMASAC, entrenar_masac, evaluar_masac, guardar_masac

    grafo = json.loads(args.grafo.read_text(encoding='utf-8'))
    p = parametros_de(json.loads(args.parametros.read_text(encoding='utf-8')))
    if args.dispositivo == 'cuda':
        import torch

        if not torch.cuda.is_available():
            # Como el gemelo (086:RF-129): sin la GPU pedida no se entrena en la CPU en silencio.
            motivo = 'no hay GPU CUDA: se pidió entrenar MASAC en CUDA y no se entrena en la CPU'
            print(f'ERROR: {motivo}')
            if args.salida:
                args.salida.parent.mkdir(parents=True, exist_ok=True)
                args.salida.write_text(json.dumps({'entrenado': False, 'sin_gpu': True, 'motivo': motivo},
                                                  ensure_ascii=False), encoding='utf-8')
            return 3
        from convertersmartgrid.aplicacion.trabajadores_ml import turno_gpu
        turno = turno_gpu('masac-obras')
    else:
        turno = nullcontext()
    entorno = EntornoAgente(grafo, p, por_subred=args.por_subred)                    # 114:RF-41
    t0 = time.perf_counter()
    with turno:                                                  # 043:RF-6: la GPU, con el turno de todos
        cfg = ConfigMASAC(episodios=args.episodios, semilla=args.semilla, **_hiperparametros(args))   # 114:RF-31
        agente, curva = entrenar_masac(entorno, cfg, dispositivo=args.dispositivo, metricas=args.metricas)
        r = evaluar_masac(entorno, agente)
    segundos = round(time.perf_counter() - t0, 1)
    mejor = getattr(agente, 'mejor', None)
    # 114:RF-103: con qué acciones se entrenó; ``examinar`` rechaza las de otro contrato.
    guardar_masac(args.modelo_salida, agente, semilla=args.semilla, episodios=args.episodios, parametros=asdict(p),
                  agentes=len(entorno.possible_agents), mejor=mejor, acciones=CONTRATO_ACCIONES)
    salida = {'entrenado': True, 'dispositivo': args.dispositivo, 'episodios': args.episodios, 'semilla': args.semilla,
              'segundos': segundos, 'agentes': len(entorno.possible_agents), 'evaluacion': r,
              'curva': [round(x, 3) for x in curva], 'modelo': str(args.modelo_salida), 'en_uso': False,
              'config': asdict(cfg), 'mejor': mejor}
    print(f'MASAC: {args.episodios} episodios en {args.dispositivo} ({segundos} s), en norma {r["en_norma"]}, obras '
          f'{r["costo"]:.1f}, retorno {r["retorno"]:.2f}; la política no se pone en uso.')
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(json.dumps(salida, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    return 0


def transferencias(args) -> int:
    """114:RF-59 a RF-62: MASAC en las transferencias entre 2 o 3 alimentadores, frente a recorrerlas todas."""
    from dataclasses import asdict

    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgenteError, parametros_de
    from convertersmartgrid.adaptadores.masac_politica import ConfigMASAC, entrenar_masac, evaluar_masac
    from convertersmartgrid.adaptadores.masac_sombra import quien_acierta
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio, referencia_exhaustiva

    grafo = json.loads(args.grafo.read_text(encoding='utf-8'))
    p = parametros_de(json.loads(args.parametros.read_text(encoding='utf-8')))
    try:
        referencia = referencia_exhaustiva(entorno_de_estudio(grafo, args.alimentadores, p, acciones=args.acciones))
        # La referencia mide la red entera; el entorno del entrenamiento, por subred si se pide (114:RF-41).
        entorno = entorno_de_estudio(grafo, args.alimentadores, p, acciones=args.acciones, por_subred=args.por_subred)
    except EntornoAgenteError as exc:
        print(f'ERROR: {exc}')
        return 2
    t0 = time.perf_counter()
    cfg = ConfigMASAC(episodios=args.episodios, semilla=args.semilla, **_hiperparametros(args))
    agente, curva = entrenar_masac(entorno, cfg, metricas=args.metricas)
    r = {**evaluar_masac(entorno, agente), 'segundos': round(time.perf_counter() - t0, 1)}
    acierta = quien_acierta(r, referencia)
    salida = {'estudio': entorno.estudio, 'agentes': len(entorno.possible_agents), 'masac': r,
              'referencia': referencia, 'acierta': acierta, 'curva': [round(x, 3) for x in curva], 'config': asdict(cfg)}
    print(f"MASAC: en norma {r['en_norma']}, maniobras {r['costo_maniobras']:.1f}, pérdidas {r['perdidas_mw']:.3f} MW; "
          f"todas recorridas ({referencia['combinaciones']}): en norma {referencia['en_norma']}, maniobras "
          f"{referencia['costo_maniobras']:.1f}, pérdidas {referencia['perdidas_mw']:.3f} MW. Acierta: {acierta}.")
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(json.dumps(salida, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    return 0 if acierta != 'regla' else 4


def examinar(args) -> int:
    """114:RF-26, RF-27: la política traída de Colab en la red real, frente a la escalera y a NSGA-II."""
    from convertersmartgrid.adaptadores.madrl_obras import (
        EntornoError,
        exigir_contrato,
        exigir_reglas,
    )
    from convertersmartgrid.adaptadores.masac_entorno import parametros_de
    from convertersmartgrid.adaptadores.masac_politica import cargar_masac
    from convertersmartgrid.adaptadores.masac_sombra import SombraError, examinar_politica, instalar_politica

    grafo = json.loads(args.grafo.read_text(encoding='utf-8'))
    datos = json.loads(args.parametros.read_text(encoding='utf-8'))
    p = parametros_de(datos)
    manifiesto = json.loads((args.modelo / 'modelo.json').read_text(encoding='utf-8'))
    r: dict = {'modelo': str(args.modelo), 'instalada': False}
    try:
        exigir_contrato(manifiesto, 'La política MASAC')                 # 114:RF-103
        exigir_reglas(manifiesto, 'La política MASAC')                   # 114:RF-113
    except EntornoError as exc:
        r.update(pasa=False, motivos=[str(exc)])
        print(exc)
        if args.salida:
            args.salida.parent.mkdir(parents=True, exist_ok=True)
            args.salida.write_text(json.dumps(r, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
        return 2
    # Se comparan los parámetros armados, no los diccionarios: desde el 2026-12-03 ParametrosObras guarda tuplas
    # (``modulos``, ``citas``, 114:RF-73) que el JSON trae como listas, y un manifiesto anterior a esos campos vale con
    # sus valores por defecto (sin catálogo de módulos).
    if manifiesto.get('parametros') is not None and parametros_de(manifiesto['parametros']) != p:
        r.update(pasa=False, motivos=['la política se entrenó con otros límites y costos que los de esta red'])
    else:
        try:
            r.update(examinar_politica(grafo, p, cargar_masac(args.modelo)))
        except SombraError as exc:
            r.update(pasa=False, motivos=[str(exc)])
    if r['pasa'] and args.instalar:
        # 114:RF-57: la web propone las obras con MAPPO-GAT (``madrl_puerta.py aplicar --instalar``); la MASAC que pasa
        # queda en la carpeta pedida, para compararla, y no en la web.
        anterior = instalar_politica(args.modelo, args.instalar)
        r.update(instalada=True, destino=str(args.instalar), anterior=str(anterior) if anterior else None)
    for m in r['motivos']:
        print(m)
    print('Pasa la puerta en sombra' + (f' y queda en {args.instalar}' if r['instalada'] else '') if r['pasa']
          else 'No pasa la puerta: nada cambia')
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(json.dumps(r, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    return 0 if r['pasa'] else 4


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Agente MASAC de obras: caso de juguete, API de PettingZoo, modo sombra, '
                                            'entrenamiento desde ficheros y su puerta local (spec 114).')
    sub = p.add_subparsers(dest='orden', required=True)
    j = sub.add_parser('juguete', help='MASAC frente al azar, la escalera, NSGA-II y la PPO de la 074, con semilla fija')
    j.add_argument('--semilla', type=int, default=1)
    j.add_argument('--episodios', type=int, default=80)
    j.add_argument('--episodios-azar', type=int, default=50)
    j.add_argument('--iteraciones-ppo', type=int, default=40)
    j.add_argument('--salida', type=Path)
    j.add_argument('--modelo-salida', type=Path, help='Carpeta donde queda la política MASAC y su manifiesto')
    c = sub.add_parser('comprobar-api', help='parallel_api_test de PettingZoo sobre una red sintética sorteada')
    c.add_argument('--deps', type=Path, default=_deps_por_defecto(), help='Carpeta de las dependencias aparte')
    c.add_argument('--semilla', type=int, default=3)
    c.add_argument('--ciclos', type=int, default=50)
    s = sub.add_parser('sombra', help='Propone sobre una red sin aplicar nada y lo registra')
    s.add_argument('--grafo', type=Path, required=True, help='JSON con el grafo del oráculo')
    s.add_argument('--modelo', type=Path, required=True, help='Carpeta de la política MASAC guardada')
    s.add_argument('--registro', type=Path, required=True, help='Carpeta del registro de experiencia')
    s.add_argument('--tension-min', type=float, required=True)
    s.add_argument('--tension-max', type=float, required=True)
    s.add_argument('--carga-max', type=float, required=True, help='Cargabilidad máxima en %%')
    s.add_argument('--banco-mvar', type=float, required=True)
    s.add_argument('--costo-banco', type=float, required=True)
    s.add_argument('--costo-terna-km', type=float, help='Sin él, no se ofrecen ternas')
    s.add_argument('--candidatos', type=int, default=3, help='Los mismos con que se entrenó la política')
    s.add_argument('--max-bancos', type=int, default=3)
    s.add_argument('--costo-maniobra', type=float, required=True)
    s.add_argument('--costo-perdidas-mw', type=float, required=True)
    s.add_argument('--factor-valle', type=float, help='Demanda de valle frente a la máxima; sin él, solo máxima')
    s.add_argument('--paso-consigna', type=float, help='Paso de la consigna de las fuentes en p.u.; sin él, no se ofrece')
    s.add_argument('--protegido', action='append', help='Elemento que el operador cambió: no se ofrece (repetible)')
    s.add_argument('--salida', type=Path)
    e = sub.add_parser('entrenar', help='Entrena desde un grafo y sus parámetros, sin poner la política en uso')
    e.add_argument('--grafo', type=Path, required=True, help='JSON con el grafo del oráculo')
    e.add_argument('--parametros', type=Path, required=True, help='JSON con los límites, costos y huecos de acción')
    e.add_argument('--episodios', type=int, required=True)
    e.add_argument('--semilla', type=int, required=True)
    e.add_argument('--dispositivo', choices=('cpu', 'cuda'), default='cpu',
                   help='Dónde van las redes; con cuda y sin GPU, no entrena (114:RF-25)')
    e.add_argument('--salida', type=Path, help='JSON con la evaluación y la curva')
    e.add_argument('--modelo-salida', type=Path, required=True, help='Carpeta de la política y su manifiesto')
    e.add_argument('--metricas', type=Path, help='CSV con una fila por episodio (114:RF-66)')
    e.add_argument('--por-subred', action='store_true',
                   help='Los pasos de los alimentadores, con el flujo de su subred; la red entera al terminar (114:RF-41)')
    for campo, tipo in HIPERPARAMETROS.items():                 # 114:RF-31: sin ellos, los de ConfigMASAC
        e.add_argument('--' + campo.replace('_', '-'), type=tipo, dest=campo, help=f'ConfigMASAC.{campo}')
    t = sub.add_parser('transferencias', help='MASAC en las transferencias entre 2 o 3 alimentadores (114:RF-59)')
    t.add_argument('--grafo', type=Path, required=True, help='JSON con el grafo del oráculo')
    t.add_argument('--parametros', type=Path, required=True, help='JSON con los límites, costos y huecos de acción')
    t.add_argument('--alimentadores', nargs='+', required=True, help='2 o 3 códigos de alimentador')
    t.add_argument('--acciones', choices=('transferencias', 'todas'), default='transferencias',
                   help='Solo transferencias, o además obras y tomas (114:RF-67)')
    t.add_argument('--episodios', type=int, required=True)
    t.add_argument('--semilla', type=int, required=True)
    t.add_argument('--metricas', type=Path, help='CSV con una fila por episodio (114:RF-66)')
    t.add_argument('--salida', type=Path, help='JSON con la evaluación y la referencia')
    t.add_argument('--por-subred', action='store_true',
                   help='Los pasos de los alimentadores, con el flujo de su subred; la red entera al terminar (114:RF-41)')
    for campo, tipo in HIPERPARAMETROS.items():
        t.add_argument('--' + campo.replace('_', '-'), type=tipo, dest=campo, help=f'ConfigMASAC.{campo}')
    d = sub.add_parser('estudios', help='Pares de alimentadores con transferencias y su referencia, sin entrenar (114:RF-91)')
    d.add_argument('--grafo', type=Path, required=True, help='JSON con el grafo del oráculo')
    d.add_argument('--parametros', type=Path, required=True, help='JSON con los límites, costos y huecos de acción')
    d.add_argument('--por-clase', type=int, default=1, help='Cuántos de un mismo sistema y cuántos entre sistemas')
    d.add_argument('--salida', type=Path)
    x = sub.add_parser('examinar', help='Puerta local: la política frente a la escalera y a NSGA-II en la red real')
    x.add_argument('--modelo', type=Path, required=True, help='Carpeta de la política traída')
    x.add_argument('--grafo', type=Path, required=True, help='La red del proyecto con sus nombres reales')
    x.add_argument('--parametros', type=Path, required=True, help='Los parámetros con que se preparó el paquete')
    x.add_argument('--instalar', type=Path, help='Si pasa, la deja en esta carpeta, conservando la anterior')
    x.add_argument('--salida', type=Path)
    args = p.parse_args(argv)
    return {'juguete': juguete, 'comprobar-api': comprobar_api, 'sombra': sombra, 'entrenar': entrenar,
            'examinar': examinar, 'transferencias': transferencias, 'estudios': estudios}[args.orden](args)


if __name__ == '__main__':
    raise SystemExit(main())

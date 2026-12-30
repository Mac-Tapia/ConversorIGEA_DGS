#!/usr/bin/env python
"""Entrena, comprueba y pone en sombra el agente MASAC de obras (spec 114).

Desde el 2026-12-03 (114:RF-55) la web propone las obras con MAPPO-GAT (``tools/madrl_entrenar.py``); MASAC se queda
para comparar en las obras y para las transferencias de 2 o 3 alimentadores (114:RF-59).

Ocho órdenes, sin DIgSILENT:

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
- ``horario``: el entorno de las 24 horas del día de máxima de un módulo (bancos, tomas y consignas, o el perfil en
  «Sin proyecto» y «Con proyecto»), su factibilidad y la puerta en sombra de la referencia horaria frente al método
  actual (073, 014, 094), sin entrenar ni aplicar nada (114:RF-44).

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
    python tools/masac_agente.py horario --grafo <json> --parametros <json> --curvas <json> --modulo bancos \
        [--con-proyecto <json>] [--consigna 1.0 --consigna 1.02] [--salida <json>]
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


def _medida(args) -> dict:
    """114:RF-167: con qué se mide cada paso: el flujo por fases del motor abierto si se pide."""
    if not getattr(args, 'por_fases', False):
        return {}
    from convertersmartgrid.adaptadores.masac_entorno import MotorAbiertoFases

    return {'evaluador': MotorAbiertoFases()}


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


def horario(args) -> int:
    """114:RF-44 (a), (b), (d): el entorno de las 24 horas de un módulo, su factibilidad y la puerta en sombra de la
    referencia horaria frente al método actual, sin entrenar ni aplicar nada."""
    from convertersmartgrid.adaptadores.masac_entorno import parametros_de
    from convertersmartgrid.adaptadores.masac_horario import (
        EntornoHorario,
        EntornoHorarioError,
        factibilidad_horaria,
        politica_de_referencia,
        puerta_horaria,
    )
    from convertersmartgrid.dominio.util import publicar_duradero

    grafo = json.loads(args.grafo.read_text(encoding='utf-8'))
    p = parametros_de(json.loads(args.parametros.read_text(encoding='utf-8')))
    curvas = json.loads(args.curvas.read_text(encoding='utf-8'))
    con = json.loads(args.con_proyecto.read_text(encoding='utf-8')) if args.con_proyecto else None
    try:
        entorno = EntornoHorario(grafo, curvas, p, args.modulo, con_proyecto=con, consignas_pu=args.consigna or None,
                                 protegidos=args.protegido or ())
    except EntornoHorarioError as exc:
        print(f'Sin entorno: {exc}')
        return 2
    r: dict = {'factibilidad': factibilidad_horaria(entorno)}
    f = r['factibilidad']
    print(f"Módulo {args.modulo}: {len(entorno.possible_agents)} agentes, casos {', '.join(entorno.casos)}, horas de "
          f"valle {', '.join(map(str, entorno.horas_valle)) or 'ninguna'}.")
    print('Factible con sus propias acciones.' if f['factible'] else f['motivo'])
    if f['factible']:
        r['puerta'] = puerta_horaria(entorno, politica_de_referencia(entorno))
        g = r['puerta']
        print(f"Referencia horaria frente al método actual ({g['regla']}): {g['veredicto']}; horas fuera de norma "
              f"{g['metodo']['horas_fuera_de_norma']} → {g['agente']['horas_fuera_de_norma']}, energía perdida "
              f"{g['metodo']['energia_perdida_kwh']:.1f} → {g['agente']['energia_perdida_kwh']:.1f} kWh, "
              f"{g['agente']['maniobras']} maniobras. En sombra: nada se aplica.")
    for aviso in entorno.avisos:
        print(f'Aviso: {aviso}')
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(args.salida, json.dumps(r, ensure_ascii=False, indent=2, default=float))
    return 0 if f['factible'] else 2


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
                   'entropia_objetivo': float, 'inicio': int, 'recorte_gradiente': float, 'paciencia': int, 'alfa_inicial': float}


def _hiperparametros(args) -> dict:
    return {k: getattr(args, k) for k in HIPERPARAMETROS if getattr(args, k, None) is not None}


def _politica_del_arnes(carpeta: Path, agente, dispositivo: str):
    """La política recién guardada en la forma del arnés de hilos; su versión es la huella de sus pesos, para que un
    registro no se retome con otra política (114:RF-118)."""
    import hashlib

    from convertersmartgrid.adaptadores.arnes_agentes import PoliticaDeNiveles

    huella = hashlib.sha256((carpeta / 'masac.pt').read_bytes()).hexdigest()[:16]
    return PoliticaDeNiveles(agente, f'masac:{huella}', usa_gpu=dispositivo == 'cuda')


def _examen_en_el_arnes(args, politica, usadas, entornos) -> dict:
    """114:RF-118, RF-123: la política juega cada red del paquete en el arnés de hilos, con su registro de episodios
    junto a la política; cada episodio queda juzgado con las reglas del conversor (admitido y sus motivos)."""
    import re

    from convertersmartgrid.adaptadores.arnes_agentes import Arnes, Trabajo

    trabajos = []
    for red, e in zip(usadas, entornos, strict=True):
        nombre = 'principal' if red.principal else re.sub(r'[^A-Za-z0-9_.-]', '_', str(red.seudonimo))
        trabajos.append(Trabajo(f'masac_{nombre}', lambda e=e: e, politica, int(args.episodios_arnes), args.semilla))
    examen = {}
    for nombre, res in Arnes(args.modelo_salida / 'arnes').correr(trabajos).items():
        admitidos = sum(bool(x['admitido']) for x in res.episodios)
        examen[nombre] = {'episodios': res.hechos, 'nuevos': res.nuevos, 'admitidos': admitidos,
                          'en_norma': sum(bool(x['en_norma']) for x in res.episodios), 'error': res.error,
                          'registro': str(res.registro)}
        if res.error:
            print(f'Arnés: {nombre} no se jugó ({res.error})')
        else:
            print(f'Arnés: {nombre}, {res.nuevos} episodios nuevos, {admitidos} admitidos por las reglas del conversor')
    return examen


def _examen_por_anios(args, politica, grafo, p, entorno) -> dict | None:
    """114:RF-115, RF-116 y RF-120: la política y la escalera juegan los años del PIDE (``--anios-pide``: ``anios``,
    ``anio_base``, ``factores`` por alimentador y año y, si se tienen, los costos de la escalera en ``recompensa`` y los
    ``pesos`` de los criterios); de cada una, su recompensa vectorial, el frente junto a la política y su cartera
    llevada a los módulos. Lo que falta se dice; nunca se supone."""
    from convertersmartgrid.adaptadores.madrl_anios import AniosError, EntornoAnios
    from convertersmartgrid.adaptadores.madrl_modulos import evaluar_por_anios
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgenteError

    try:
        d = json.loads(args.anios_pide.read_text(encoding='utf-8'))
        factores = {str(a): {int(k): float(v) for k, v in f.items()} for a, f in d['factores'].items()}
        anios = [int(a) for a in d['anios']]

        def crear():
            return EntornoAnios(grafo, p, anios, anio_base=d.get('anio_base'), factores=factores,
                                por_subred=args.por_subred, **_medida(args))
        prueba = crear()
    except (AniosError, EntornoAgenteError, KeyError, TypeError, ValueError, AttributeError) as exc:
        print(f'Por años: no se evalúa ({exc})')
        return None
    politicas = {}
    if (prueba.dimensiones(), prueba.tam_estado) == (entorno.dimensiones(), entorno.tam_estado):
        politicas['masac'] = politica
    else:
        print('Por años: la observación por años no tiene las dimensiones del actor; solo juega la escalera')
    hecho = evaluar_por_anios(args.modelo_salida / 'arnes_anios', crear, politicas, semilla=args.semilla,
                              recompensa=d.get('recompensa'), pesos=d.get('pesos'), carpeta_frente=args.modelo_salida)
    for aviso in hecho['avisos']:
        print(f'Por años: {aviso}')
    resumen = {}
    for nombre, fila in hecho['por_politica'].items():
        modulos = fila.get('modulos') or {}
        resumen[nombre] = {'en_norma': fila['resultado'].get('en_norma'),
                           'costo_obras': fila['resultado'].get('costo_obras'), 'admitido': fila['admitido'],
                           'recompensa': fila.get('recompensa'), 'obras': len(modulos.get('cartera') or []),
                           'avisos_al_vnr': len(modulos.get('vnr') or []),
                           'avisos': [*fila.get('avisos', []), *modulos.get('avisos', [])]}
        print(f"Por años: {nombre}, en norma {resumen[nombre]['en_norma']}, {resumen[nombre]['obras']} obras")
    return {'politicas': resumen, 'avisos': hecho['avisos'], 'frente': 'frente' in hecho}


def _escalera_de_los_sistemas(args, usadas, p) -> dict | None:
    """114:RF-115, RF-132: con varias redes en el paquete, la escalera del conversor juega por años la red unida de
    todos los sistemas (``factores_por_red`` del ``--anios-pide``: seudónimo → alimentador → año → factor), con su
    registro en el arnés. El actor de MASAC no la juega: la red unida tiene otros agentes que los de su entrenamiento."""
    from convertersmartgrid.adaptadores.madrl_anios import AniosError, EntornoAnios, unir_redes
    from convertersmartgrid.adaptadores.madrl_modulos import evaluar_por_anios
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgenteError

    d = json.loads(args.anios_pide.read_text(encoding='utf-8'))
    por_red = d.get('factores_por_red')
    if not isinstance(por_red, dict):
        print('Por años: sin factores_por_red, la red unida de los sistemas no se juega')
        return None
    try:
        unida = unir_redes({str(red.seudonimo): red.grafo for red in usadas})
        factores = {unida.codigos[s][c]: {int(k): float(v) for k, v in f.items()}
                    for s, por_alim in por_red.items() for c, f in por_alim.items()}
        anios = [int(a) for a in d['anios']]

        def crear():
            return EntornoAnios(unida.grafo, p, anios, anio_base=d.get('anio_base'), factores=factores,
                                estructura=unida.estructura, por_subred=args.por_subred, **_medida(args))
        crear()
    except (AniosError, EntornoAgenteError, KeyError, TypeError, ValueError, AttributeError) as exc:
        print(f'Por años: la red unida de los sistemas no se juega ({exc})')
        return None
    hecho = evaluar_por_anios(args.modelo_salida / 'arnes_sistemas', crear, {}, semilla=args.semilla,
                              recompensa=d.get('recompensa'), pesos=d.get('pesos'))
    fila = hecho['por_politica'].get('escalera')
    for aviso in hecho['avisos']:
        print(f'Por años, red unida: {aviso}')
    if fila is None:
        return {'redes': len(usadas), 'avisos': hecho['avisos']}
    print(f"Por años: la escalera en la red unida de {len(usadas)} sistemas, en norma {fila['resultado'].get('en_norma')}")
    return {'redes': len(usadas), 'en_norma': fila['resultado'].get('en_norma'),
            'costo_obras': fila['resultado'].get('costo_obras'), 'admitido': fila['admitido'], 'avisos': hecho['avisos']}


def _entorno_de_los_rollouts(args, grafo, p, entorno, retraso) -> tuple:
    """114:RF-142: el entorno por años en que juegan los episodios del entrenamiento: los años y las obras aprobadas de
    ``--anios-pide`` y, con el dataset regulatorio, el retraso de cada aprobada sorteado en cada episodio. Si no se puede
    formar, o no tiene las dimensiones del actor, se dice y se entrena en la red de un año, como antes."""
    from convertersmartgrid.adaptadores.madrl_anios import AniosError
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgenteError
    from convertersmartgrid.adaptadores.rollouts_por_anios import (
        RolloutsError,
        distribucion_de,
        entorno_por_anios,
        leer_anios_pide,
    )

    if getattr(args, 'anios_pide', None) is None:
        print('Por años: sin --anios-pide no hay años que jugar; se entrena en la red de un año')
        return entorno, {'usado': False, 'motivo': 'sin --anios-pide'}
    if getattr(args, 'penalidad_convergencia', None) is not None:
        print('Por años: la penalidad de convergencia solo va en la red de un año; los años juegan sin ella')
    try:
        datos = leer_anios_pide(args.anios_pide)
        dist = distribucion_de(retraso)
        e = entorno_por_anios(grafo, p, datos, dist, por_subred=args.por_subred, **_medida(args))
    except (RolloutsError, AniosError, EntornoAgenteError) as exc:
        print(f'Por años: no se entrena por años ({exc}); se entrena en la red de un año')
        return entorno, {'usado': False, 'motivo': str(exc)}
    if (e.dimensiones(), e.tam_estado) != (entorno.dimensiones(), entorno.tam_estado):
        print('Por años: el entorno por años da otras dimensiones al actor; se entrena en la red de un año')
        return entorno, {'usado': False, 'motivo': 'otras dimensiones del actor'}
    for aviso in datos.avisos:
        print(f'Por años: {aviso}')
    print(f'Por años: los episodios juegan {datos.anios[0]}–{datos.anios[-1]} con {len(datos.vinculantes)} obras '
          'aprobadas' + ('; su retraso se sortea en cada episodio' if dist is not None else
                         '; sin el dataset regulatorio, cada una entra en su año'))
    return e, {'usado': True, '_datos': datos}


def entrenar(args) -> int:
    """114:RF-24, RF-25: la política desde ficheros, sin ponerla en uso; con CUDA, en la GPU y con el turno común."""
    from contextlib import nullcontext
    from dataclasses import asdict

    from convertersmartgrid.adaptadores.madrl_obras import CONTRATO_ACCIONES
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, EntornoAgenteError, parametros_de
    from convertersmartgrid.adaptadores.masac_politica import (
        MASAC,
        ConfigMASAC,
        entrenar_masac,
        evaluar_masac,
        guardar_masac,
        preentrenar_coordinador_masac,
        transiciones_de_demostraciones,
    )
    from convertersmartgrid.adaptadores.sistemas_paquete import SistemasError, redes_del_paquete, resumen_de_redes

    try:
        redes, avisos = redes_del_paquete(args.grafo, getattr(args, 'sistemas', None))
    except SistemasError as exc:
        print(f'ERROR: {exc}')
        return 2
    for aviso in avisos:
        print(f'Sistemas: {aviso}')
    grafo = redes[0].grafo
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
    # 114:RF-110 y la regla «flujo_que_converge»: con la penalidad, cada paso cuyo flujo no converge cuesta; sin ella, la
    # recompensa es la de siempre y una política ya entrenada se compara con la misma vara.
    clase_entorno, opciones_entorno = EntornoAgente, _medida(args)                    # 114:RF-167
    if getattr(args, 'penalidad_convergencia', None) is not None:
        from convertersmartgrid.adaptadores.correcciones_convergencia import EntornoQueConverge
        clase_entorno, opciones_entorno = EntornoQueConverge, {
            **opciones_entorno, 'penalidad_convergencia': args.penalidad_convergencia}
        print(f'Convergencia: cada paso que no converge cuesta {args.penalidad_convergencia} presupuestos')
    patron, periodo_patron = None, 0
    if getattr(args, 'patron_curvas', None) is not None:
        # 114:RF-93, RF-94: las redes de los demás sistemas no traen su demanda medida; su escenario sale del patrón de
        # las curvas de cabecera que sí se midieron. Un patrón que no se puede formar se dice y esas redes juegan con la
        # demanda de su captura, sin inventar un crecimiento.
        from convertersmartgrid.adaptadores.masac_escenarios import escenario_de_patron, patron_de_curvas
        try:
            datos = json.loads(args.patron_curvas.read_text(encoding='utf-8'))
            patron = patron_de_curvas({str(a): {int(k): v for k, v in por_anio.items()}
                                       for a, por_anio in datos['curvas'].items()}, origen=str(datos.get('origen') or ''))
            periodo_patron = int(datos['periodo'])
            print(f'Patrón de demanda: {patron.alimentadores} alimentadores medidos de {patron.origen}, '
                  f'{len(patron.tasas)} tasas; periodo de {periodo_patron} años')
        except (EntornoAgenteError, KeyError, TypeError, ValueError, AttributeError) as exc:
            patron = None
            print(f'Patrón de demanda: no se usa ({exc}); las demás redes juegan con la demanda de su captura')
    entorno = clase_entorno(grafo, p, por_subred=args.por_subred, **opciones_entorno)  # 114:RF-41
    # 114:RF-123: las redes de los demás sistemas del paquete, cada una con sus parámetros; una que no encaja con el
    # mismo actor (otros huecos de acción) o que no se puede montar se dice y no entra.
    usadas, otros = [redes[0]], []
    for red in redes[1:]:
        pr = parametros_de(json.loads(red.parametros.read_text(encoding='utf-8'))) if red.parametros.is_file() else p
        try:
            escenario = (escenario_de_patron(patron, red.grafo, periodo=periodo_patron) if patron is not None
                         else None)
            e = clase_entorno(red.grafo, pr, por_subred=args.por_subred, escenario=escenario, **opciones_entorno)
        except EntornoAgenteError as exc:
            print(f'Sistemas: {red.seudonimo} no entra ({exc})')
            continue
        if (e.dimensiones(), e.tam_estado) != (entorno.dimensiones(), entorno.tam_estado):
            print(f'Sistemas: {red.seudonimo} no entra: sus parámetros dan otras dimensiones al actor')
            continue
        usadas.append(red)
        otros.append(e)
    entornos = [entorno, *otros]
    if otros:
        print(f'Sistemas: {len(entornos)} redes; cada episodio juega una elegida con la semilla')
    retraso = None
    if getattr(args, 'regulatorio', None) is not None:
        # 114:RF-131: como MAPPO-GAT; un paquete sin el dataset entrena como antes y lo dice.
        from convertersmartgrid.aplicacion.dataset_regulatorio import retraso_del_paquete
        retraso = retraso_del_paquete(args.regulatorio)
        print('Retraso de las obras aprobadas: ' + (f"medio {retraso['distribucion']['media_anios']:.2f} años"
                                                    if retraso['usado'] else f"sin el dataset ({retraso['motivo']})"))
    cfg = ConfigMASAC(episodios=args.episodios, semilla=args.semilla, **_hiperparametros(args))   # 114:RF-31
    previas: list = []
    extra: dict = {}
    de_entrenamiento = entorno
    if getattr(args, 'rollouts_por_anios', False):
        de_entrenamiento, extra['rollouts_por_anios'] = _entorno_de_los_rollouts(args, grafo, p, entorno, retraso)
    if getattr(args, 'pide', None) is not None:
        # 113:RF-125 a RF-127: como MAPPO-GAT; sin la carpeta, el guion lo dice y entrena como antes.
        from convertersmartgrid.adaptadores.madrl_pide import lineas_del_pide, lo_del_pide_del_paquete
        extra['pide'] = lo_del_pide_del_paquete(args.pide)
        for linea in lineas_del_pide(extra['pide']):
            print(linea)
    if getattr(args, 'transiciones', None) is not None:
        # 114:RF-56 en MASAC (auditoría del 2026-12-08): las obras de la escalera de cada red, medidas por DIgSILENT,
        # entran en la memoria de SAC antes del primer episodio. Sin episodios, la memoria empieza vacía como antes.
        from convertersmartgrid.adaptadores.coordinacion_agentes import AlmacenEpisodios
        from convertersmartgrid.adaptadores.madrl_politica import demostraciones_de
        cuenta_t = {'demostraciones': 0, 'jugadas': 0, 'fuera': 0, 'transiciones': 0}
        for red, e in zip(usadas, entornos, strict=True):
            carpeta = args.transiciones if red.principal else red.episodios(args.transiciones.name)
            nombre = 'el proyecto elegido' if red.principal else f'el sistema {red.seudonimo}'
            if not carpeta.is_dir():
                print(f'Transiciones: sin episodios de {nombre}')
                continue
            demos, avisos_t = demostraciones_de(AlmacenEpisodios(carpeta).episodios(tipo='obras'))
            for aviso in avisos_t:
                print(f'Transiciones: {aviso}')
            nuevas, c = transiciones_de_demostraciones(e, demos, escalar=cfg.escalar_recompensa,
                                                         descuento=cfg.descuento)
            previas += nuevas
            for k in cuenta_t:
                cuenta_t[k] += c[k]
        extra['transiciones_previas'] = cuenta_t
        print(f"Transiciones: {cuenta_t['transiciones']} de {cuenta_t['jugadas']} episodios de la escalera en la memoria; "
              f"{cuenta_t['fuera']} obras que el entorno no ofrece")
    reparto: dict = {}
    if getattr(args, 'demostraciones', None) is not None:
        from convertersmartgrid.adaptadores.madrl_pide import leer_demostraciones_coordinador, prior_de_tipos
        filas, avisos_c = leer_demostraciones_coordinador(args.demostraciones)
        for aviso in avisos_c:
            print(f'Coordinador: {aviso}')
        reparto, cuenta_c = prior_de_tipos(filas)
        extra['coordinador'] = cuenta_c
        if filas and not reparto:
            print('Coordinador: ninguna familia de las carteras tiene escalón en el entorno; no enseña')
    t0 = time.perf_counter()
    with turno:                                                  # 043:RF-6: la GPU, con el turno de todos
        agente = None
        if reparto:
            # 114:RF-124: primero la clase de obra de las carteras de PIDE; luego SAC con la memoria de la escalera.
            agente = MASAC.para(entorno, cfg, args.dispositivo)
            extra['coordinador'].update(preentrenar_coordinador_masac(agente, entornos, reparto,
                                                                      epocas=args.epocas_coordinador,
                                                                      semilla=args.semilla))
            print(f"Coordinador: {extra['coordinador']['demostraciones']} demostraciones de carteras de PIDE; reparto "
                  + ', '.join(f'{t} {v:.0%}' for t, v in reparto.items()))
        agente, curva = entrenar_masac(de_entrenamiento, cfg, dispositivo=args.dispositivo, metricas=args.metricas,
                                       entornos=otros, previas=previas, agente=agente)
        r = evaluar_masac(entorno, agente)
        if de_entrenamiento is not entorno:
            # 114:RF-142: lo sorteado en el entrenamiento, y la política sin azar en los años con las aprobadas a tiempo.
            from convertersmartgrid.adaptadores.rollouts_por_anios import resumen_masac
            datos_anios = extra['rollouts_por_anios'].pop('_datos')
            resumen = resumen_masac(de_entrenamiento, datos_anios)
            de_entrenamiento.retraso = None
            evaluacion = evaluar_masac(de_entrenamiento, agente)
            extra['rollouts_por_anios'] = {'usado': True, **resumen, 'evaluacion': {k: evaluacion.get(k) for k in
                                                                     ('en_norma', 'costo', 'violacion', 'retorno')}}
            ra = extra['rollouts_por_anios']
            print(f"Por años: {ra['episodios']} episodios sorteados, {ra['con_retraso']} con alguna aprobada tarde "
                  f"({ra['obras_tarde']} obras); en norma {ra['evaluacion'].get('en_norma')}")
        if otros:
            extra['sistemas'] = [{**s, **{k: evaluar_masac(e, agente)[k] for k in ('en_norma', 'costo')}}
                                 for s, e in zip(resumen_de_redes(usadas, agente.episodios_por_red), entornos,
                                                 strict=True)]
    segundos = round(time.perf_counter() - t0, 1)
    mejor = getattr(agente, 'mejor', None)
    # 114:RF-103: con qué acciones se entrenó; ``examinar`` rechaza las de otro contrato. 114:RF-135: y la huella de la
    # disposición de huecos de este código, que ``examinar`` compara antes de medir (RF-136).
    from convertersmartgrid.adaptadores.masac_entorno import huella_disposicion
    guardar_masac(args.modelo_salida, agente, semilla=args.semilla, episodios=args.episodios, parametros=asdict(p),
                  agentes=len(entorno.possible_agents), mejor=mejor, acciones=CONTRATO_ACCIONES,
                  disposicion=huella_disposicion(), por_fases=bool(entorno.fases),            # 114:RF-167
                  **({'retraso_obras': retraso} if retraso is not None else {}), **extra)
    salida = {'entrenado': True, 'dispositivo': args.dispositivo, 'episodios': args.episodios, 'semilla': args.semilla,
              'segundos': segundos, 'agentes': len(entorno.possible_agents), 'evaluacion': r,
              'curva': [round(x, 3) for x in curva], 'modelo': str(args.modelo_salida), 'en_uso': False,
              'config': asdict(cfg), 'mejor': mejor,
              **({'retraso_obras': retraso} if retraso is not None else {}), **extra}
    print(f'MASAC: {args.episodios} episodios en {args.dispositivo} ({segundos} s), en norma {r["en_norma"]}, obras '
          f'{r["costo"]:.1f}, retorno {r["retorno"]:.2f}; la política no se pone en uso.')
    politica = _politica_del_arnes(args.modelo_salida, agente, args.dispositivo)
    salida['arnes'] = _examen_en_el_arnes(args, politica, usadas, entornos)
    if getattr(args, 'anios_pide', None) is not None:
        salida['por_anios'] = _examen_por_anios(args, politica, grafo, p, entorno)
        if len(usadas) > 1:
            salida['por_anios_sistemas'] = _escalera_de_los_sistemas(args, usadas, p)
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
        entorno = entorno_de_estudio(grafo, args.alimentadores, p, acciones=args.acciones, por_subred=args.por_subred,
                                      **_medida(args))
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
    from convertersmartgrid.adaptadores.masac_entorno import motivo_de_disposicion, parametros_de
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
        # 114:RF-136: con la disposición de huecos del entrenamiento, o no se mide: medirla con la de hoy la juzgaba
        # contra la red («otros huecos de acción que los de esta red») por un cambio del código.
        motivo = motivo_de_disposicion({**manifiesto, 'revision': getattr(args, 'revision', None)}, p,
                                       'La política MASAC')
        if motivo:
            raise EntornoError(motivo)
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
        except ValueError as exc:                                   # SombraError es ValueError; 114:RF-170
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
    p = argparse.ArgumentParser(description='Agente MASAC de transferencias (familia MADRL): caso de juguete, API de PettingZoo, modo sombra, '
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
    e.add_argument('--regulatorio', type=Path,
                   help='114:RF-131: carpeta del dataset regulatorio del paquete; aprende el retraso de entrada de las '
                        'obras aprobadas, lo mide con las empresas de validación y lo guarda con el modelo')
    e.add_argument('--pide', type=Path,
                   help='113:RF-125, RF-126: carpeta pide/ del paquete; aprende los límites del diagnóstico de los tres '
                        'casos, mide su exactitud y deja la elegida por los criterios del PIDE de cada problema')
    e.add_argument('--sistemas', type=Path,
                   help='114:RF-123: sistemas.json del paquete; cada episodio juega la red de un sistema elegida con la '
                        'semilla, con sus parámetros. Sin él, solo --grafo')
    e.add_argument('--transiciones', type=Path,
                   help='114:RF-56: carpeta de episodios de la escalera (la de cada sistema, con el mismo nombre); sus '
                        'obras medidas por DIgSILENT entran en la memoria de SAC antes de explorar')
    e.add_argument('--demostraciones', type=Path,
                   help='114:RF-124: carpeta con las demostraciones del coordinador (carteras de PIDE); el actor de '
                        'los alimentadores aprende qué clase de obra eligen antes de SAC')
    e.add_argument('--epocas-coordinador', type=int, default=30, help='114:RF-124: épocas del coordinador')
    e.add_argument('--penalidad-convergencia', type=float,
                   help='Presupuestos que cuesta cada paso cuyo flujo no converge; sin ella, la recompensa de siempre')
    e.add_argument('--patron-curvas', type=Path,
                   help='JSON {origen, periodo, curvas: {alimentador: {año: valores}}}: escenario de las demás redes')
    e.add_argument('--episodios-arnes', type=int, default=1,
                   help='Episodios del examen de cada red en el arnés de hilos, con su registro junto a la política')
    e.add_argument('--anios-pide', type=Path,
                   help='JSON {anios, anio_base, factores[, vinculantes, recompensa, pesos]}: examen por años del PIDE')
    e.add_argument('--rollouts-por-anios', action='store_true',
                   help='114:RF-142: los episodios del entrenamiento juegan los años de --anios-pide, con sus obras '
                        'aprobadas y el retraso de --regulatorio sorteado en cada episodio')
    e.add_argument('--por-subred', action='store_true',
                   help='Los pasos de los alimentadores, con el flujo de su subred; la red entera al terminar (114:RF-41)')
    e.add_argument('--por-fases', action='store_true',
                   help='114:RF-167: medir cada paso con el flujo por fases del motor abierto, como la puerta y la web')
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
    t.add_argument('--por-fases', action='store_true',
                   help='114:RF-167: medir cada paso con el flujo por fases del motor abierto, como la puerta y la web')
    for campo, tipo in HIPERPARAMETROS.items():
        t.add_argument('--' + campo.replace('_', '-'), type=tipo, dest=campo, help=f'ConfigMASAC.{campo}')
    d = sub.add_parser('estudios', help='Pares de alimentadores con transferencias y su referencia, sin entrenar (114:RF-91)')
    d.add_argument('--grafo', type=Path, required=True, help='JSON con el grafo del oráculo')
    d.add_argument('--parametros', type=Path, required=True, help='JSON con los límites, costos y huecos de acción')
    d.add_argument('--por-clase', type=int, default=1, help='Cuántos de un mismo sistema y cuántos entre sistemas')
    d.add_argument('--salida', type=Path)
    h = sub.add_parser('horario', help='Entorno de las 24 horas de bancos, tomas o perfil, su factibilidad y su puerta '
                                       'frente al método actual, sin entrenar (114:RF-44)')
    h.add_argument('--grafo', type=Path, required=True, help='JSON con el grafo del oráculo («Sin proyecto»)')
    h.add_argument('--parametros', type=Path, required=True, help='JSON con los límites, costos y huecos de acción')
    h.add_argument('--curvas', type=Path, required=True,
                   help='JSON {alimentador: 24 valores} con la curva del día de máxima de cada alimentador')
    h.add_argument('--modulo', choices=('bancos', 'tomas', 'perfil'), required=True)
    h.add_argument('--con-proyecto', type=Path, help='JSON con el grafo de «Con proyecto», para el perfil')
    h.add_argument('--consigna', type=float, action='append', help='Consigna de las fuentes que se prueba (repetible)')
    h.add_argument('--protegido', action='append', help='Elemento que el operador cambió: no se mueve (repetible)')
    h.add_argument('--salida', type=Path)
    x = sub.add_parser('examinar', help='Puerta local: la política frente a la escalera y a NSGA-II en la red real')
    x.add_argument('--modelo', type=Path, required=True, help='Carpeta de la política traída')
    x.add_argument('--grafo', type=Path, required=True, help='La red del proyecto con sus nombres reales')
    x.add_argument('--parametros', type=Path, required=True, help='Los parámetros con que se preparó el paquete')
    x.add_argument('--instalar', type=Path, help='Si pasa, la deja en esta carpeta, conservando la anterior')
    x.add_argument('--revision', help='Revisión con que se entrenó (la del candidato), para decirla si no se mide')
    x.add_argument('--salida', type=Path)
    args = p.parse_args(argv)
    return {'juguete': juguete, 'comprobar-api': comprobar_api, 'sombra': sombra, 'entrenar': entrenar,
            'examinar': examinar, 'transferencias': transferencias, 'estudios': estudios,
            'horario': horario}[args.orden](args)


if __name__ == '__main__':
    # Una consola de Windows va en cp1252: la «→» del resumen horario cortaba la orden con un error.
    for _flujo in (sys.stdout, sys.stderr):
        if hasattr(_flujo, 'reconfigure'):
            _flujo.reconfigure(encoding='utf-8', errors='replace')
    raise SystemExit(main())

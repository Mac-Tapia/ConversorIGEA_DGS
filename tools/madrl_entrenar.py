#!/usr/bin/env python
"""Entrena el control MaskablePPO del piloto MADRL sobre un grafo y lo mide contra sus referencias (spec 074).

No escribe en DIgSILENT ni promueve nada: deja un JSON para la puerta. Sus dependencias van aparte del
``.venv`` compartido (``requirements-madrl.txt``). La GPU va por su turno; ``cpu`` existe solo para comprobar
el montaje con pocos pasos, porque un resultado así no es una medida del piloto.

Con ``--politica gatv2 --modelo-salida <carpeta>`` deja los pesos y su manifiesto para ``tools/madrl_puerta.py``.

Uso:
    python tools/madrl_entrenar.py --grafo <json> --tension-min 0.95 --tension-max 1.05 --carga-max 100 \
        --banco-mvar 0.3 --costo-banco 1 --pasos 20000 --dispositivo cuda --salida <json>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
if str(Path(__file__).resolve().parent) not in sys.path:  # ``_plural``, también cargado suelto (086:RF-110)
    sys.path.append(str(Path(__file__).resolve().parent))
from _plural import cuenta  # noqa: E402


def _entorno_gym(plano):
    import gymnasium as gym
    import numpy as np

    class Adaptador(gym.Env):
        def __init__(self) -> None:
            self.action_space = gym.spaces.Discrete(plano.n_acciones)
            self.observation_space = gym.spaces.Box(-np.inf, np.inf, (plano.tam_observacion,), dtype=np.float32)

        def reset(self, *, seed=None, options=None):
            super().reset(seed=seed)
            return plano.reiniciar(), {}

        def step(self, action):
            obs, recompensa, fin = plano.paso(int(action))
            return obs, float(recompensa), fin, False, {}

        def action_masks(self):
            return plano.mascara()

    return Adaptador()


def guardar_modelo(carpeta: Path, politica, parametros, redes, **extra) -> dict:
    """Los pesos de la política y con qué redes, límites y costos se entrenó: lo que la puerta necesita (074:RF-13)."""
    from convertersmartgrid.adaptadores.madrl_obras import CONTRATO_ACCIONES
    from convertersmartgrid.adaptadores.madrl_politica import guardar_mappo

    # 114:RF-103: con qué acciones se entrenó; la puerta y la web rechazan las de otro contrato.
    return guardar_mappo(carpeta, politica, parametros, redes, **{'acciones': CONTRATO_ACCIONES, **extra})


#: 074:RF-16, RF-28: los hiperparámetros de PPO que la orden puede fijar, con el campo de ``Entrenamiento`` que cambian.
HIPERPARAMETROS = {'tasa': float, 'epocas': int, 'episodios_por_iteracion': int, 'recorte': float, 'descuento': float,
                   'gae_lambda': float, 'recorte_gradiente': float, 'evaluar_cada': int, 'paciencia': int,
                   'minilotes': int}


def demostraciones(carpeta: Path) -> tuple[list, list[str]]:
    """114:RF-56: las obras elegidas por la escalera y medidas por DIgSILENT en los episodios de ``carpeta`` (los de
    ``AlmacenEpisodios``), como demostraciones para imitar."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import AlmacenEpisodios
    from convertersmartgrid.adaptadores.madrl_politica import demostraciones_de

    return demostraciones_de(AlmacenEpisodios(carpeta).episodios(tipo='obras'))


def _decir_retraso(r: dict) -> None:
    """114:RF-131: una línea con lo aprendido del dataset regulatorio, o por qué no se usó."""
    if not r.get('usado'):
        print(f"Retraso de las obras aprobadas: sin el dataset regulatorio ({r.get('motivo')})")
        return
    d, v = r['distribucion'], r['validacion']
    medida = (f"validación: KS {v['ks']:.3f}, error del retraso medio {v['error_media_anios']:.2f} años"
              if v.get('medida') else f"sin validación ({v.get('motivo')})")
    print(f"Retraso de las obras aprobadas: medio {d['media_anios']:.2f} años con {d['empresas']} empresas; {medida}")


def _planos_por_anio(args, grafo, zonas, parametros, factor_valle, retraso) -> tuple:
    """114:RF-143: los episodios de MAPPO-GAT por años de ``--anios-pide``, con las obras aprobadas y su retraso; si no
    se puede, se dice y se entrena en la red de un año, como antes."""
    from convertersmartgrid.adaptadores.rollouts_por_anios import (
        PlanosPorAnio,
        RolloutsError,
        distribucion_de,
        leer_anios_pide,
    )

    if args.politica != 'gatv2' or args.anios_pide is None:
        motivo = 'solo con gatv2' if args.politica != 'gatv2' else 'sin --anios-pide'
        print(f'Por años: {motivo}; se entrena en la red de un año')
        return None, {'usado': False, 'motivo': motivo}
    try:
        datos = leer_anios_pide(args.anios_pide)
        dist = distribucion_de(retraso)
        planos = PlanosPorAnio(grafo, parametros, datos, dist, semilla=args.semilla, zonas=zonas,
                               factor_valle=factor_valle, por_fases=args.por_fases)
    except RolloutsError as exc:
        print(f'Por años: no se entrena por años ({exc}); se entrena en la red de un año')
        return None, {'usado': False, 'motivo': str(exc)}
    for aviso in datos.avisos:
        print(f'Por años: {aviso}')
    print(f'Por años: cada episodio juega un año de {datos.anios[0]}–{datos.anios[-1]} con '
          f'{cuenta(len(datos.vinculantes), "obra aprobada", "obras aprobadas")}'
          + ('; su retraso se sortea en cada episodio' if dist is not None else '; cada una entra en su año'))
    return planos, {'usado': True}


def _ruta_parametros(args, red) -> Path | None:
    """114:RF-123: los parámetros de cada sistema son los de su carpeta en el paquete (su valle y sus costos); la red
    principal, los de ``--parametros``. Un sistema sin los suyos usa los de la principal."""
    if red is not None and not red.principal and red.parametros.is_file():
        return red.parametros
    return args.parametros


def _factor_valle(args, red=None) -> float | None:
    """114:RF-100: el factor de valle del fichero de parámetros (el del modo sombra), para medir también el valle."""
    ruta = _ruta_parametros(args, red)
    if ruta is None:
        return None
    valor = json.loads(ruta.read_text(encoding='utf-8')).get('factor_valle')
    return None if valor is None else float(valor)


def _parametros_obras(args, red=None):
    """074:RF-15: los límites del perfil del fichero de parámetros o, sin él, los de la orden, todos declarados."""
    from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
    ruta = _ruta_parametros(args, red)
    if ruta is not None:
        obras = dict(json.loads(ruta.read_text(encoding='utf-8'))['obras'])
        return ParametrosObras(**obras)
    faltan = [n for n in ('tension_min', 'tension_max', 'carga_max', 'banco_mvar', 'costo_banco') if getattr(args, n) is None]
    if faltan:
        raise SystemExit('indique --parametros, o ' + ', '.join('--' + n.replace('_', '-') for n in faltan))
    return ParametrosObras(args.tension_min, args.tension_max, args.carga_max, args.banco_mvar, args.costo_banco,
                           args.costo_terna_km, args.candidatos, args.max_bancos)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Entrena MaskablePPO en el entorno del piloto MADRL y lo compara (spec 074).')
    p.add_argument('--grafo', type=Path, required=True, help='JSON con el grafo del oráculo')
    p.add_argument('--tension-min', type=float)
    p.add_argument('--tension-max', type=float)
    p.add_argument('--carga-max', type=float, help='Cargabilidad máxima en %%')
    p.add_argument('--banco-mvar', type=float)
    p.add_argument('--costo-banco', type=float)
    p.add_argument('--costo-terna-km', type=float, help='Sin él, no se ofrecen ternas')
    p.add_argument('--parametros', type=Path, help='074:RF-15: JSON con los límites y costos del perfil (los de '
                   'masac_agente.py); manda sobre los límites sueltos')
    for campo, tipo in HIPERPARAMETROS.items():                 # 074:RF-16: sin ellos, los de Entrenamiento
        p.add_argument('--' + campo.replace('_', '-'), type=tipo, dest=campo, help=f'Entrenamiento.{campo}')
    p.add_argument('--candidatos', type=int, default=8)
    p.add_argument('--max-bancos', type=int, default=3)
    p.add_argument('--politica', choices=('maskable_ppo', 'gatv2'), default='maskable_ppo',
                   help='maskable_ppo: el control; gatv2: la política con atención y crítico central')
    p.add_argument('--iteraciones', type=int, default=40, help='Iteraciones de PPO, con gatv2')
    p.add_argument('--pasos', type=int, default=20000, help='Pasos de entrenamiento, con maskable_ppo')
    p.add_argument('--semilla', type=int, default=1)
    p.add_argument('--generaciones-nsga2', type=int, default=30,
                   help='Generaciones del NSGA-II con que se compara la política; 1 basta para comprobar el montaje')
    p.add_argument('--dispositivo', choices=('cuda', 'cpu'), required=True, help='cpu: solo para comprobar el montaje')
    p.add_argument('--deps', type=Path, default=Path(os.environ.get('CSG_MADRL_DEPS') or Path.home() / '.convertersmartgrid' / 'madrl_deps'),
                   help='Carpeta de las dependencias del piloto')
    p.add_argument('--salida', type=Path, help='JSON con el resultado')
    p.add_argument('--modelo-salida', type=Path,
                   help='Con gatv2, carpeta donde quedan los pesos y su manifiesto para tools/madrl_puerta.py')
    p.add_argument('--ocultas', type=int, default=32, help='074:RF-31: dimensión de GATv2 (128 en Colab)')
    p.add_argument('--cabezas', type=int, default=2, help='074:RF-31: cabezas de atención de GATv2 (4 en Colab)')
    p.add_argument('--metricas', type=Path, help='074:RF-33: CSV con una fila por iteración')
    p.add_argument('--episodios', type=Path,
                   help='114:RF-56: carpeta de episodios de la escalera (los de la web); con gatv2, la política los '
                        'imita antes de PPO')
    p.add_argument('--epocas-imitacion', type=int, default=50, help='114:RF-56: épocas de la imitación')
    p.add_argument('--regulatorio', type=Path,
                   help='114:RF-131: carpeta del dataset regulatorio del paquete; aprende el retraso de entrada de las '
                        'obras aprobadas de todas las distribuidoras, lo mide con las de validación y lo guarda con '
                        'el modelo')
    p.add_argument('--sistemas', type=Path,
                   help='114:RF-123: sistemas.json del paquete; con gatv2, cada episodio juega la red de un sistema '
                        'elegida con la semilla, con sus parámetros y sus episodios. Sin él, solo --grafo')
    p.add_argument('--demostraciones', type=Path,
                   help='114:RF-124: carpeta con las demostraciones del coordinador (carteras de PIDE); con gatv2, la '
                        'política aprende qué clase de obra eligen antes de imitar la escalera')
    p.add_argument('--epocas-coordinador', type=int, default=30, help='114:RF-124: épocas del coordinador')
    p.add_argument('--pide', type=Path,
                   help='113:RF-125, RF-126: carpeta pide/ del paquete; aprende los límites del diagnóstico de los tres '
                        'casos, mide su exactitud y deja la elegida por los criterios del PIDE de cada problema')
    p.add_argument('--anios-pide', type=Path,
                   help='114:RF-143: JSON {anios, anio_base, factores, vinculantes}: los años y las obras aprobadas '
                        'con que juegan los episodios con --rollouts-por-anios')
    p.add_argument('--por-fases', action='store_true',
                   help='114:RF-167: medir cada paso con el flujo por fases del motor abierto, como la puerta y la web')
    p.add_argument('--rollouts-por-anios', action='store_true',
                   help='114:RF-143: con gatv2, cada episodio juega un año de --anios-pide con las obras aprobadas que, '
                        'con el retraso de --regulatorio sorteado, ya entraron')
    args = p.parse_args(argv)
    if args.modelo_salida and args.politica != 'gatv2':
        # 074:RF-13: MaskablePPO aprende un espacio de acciones fijo, el de su red: en otra no vale.
        print('ERROR: solo la política gatv2 se guarda para aplicarla en alimentadores no vistos')
        return 2

    from convertersmartgrid.adaptadores.madrl_obras import (
        EntornoObras,
        EntornoPlano,
        comparar_controles,
        control_nsga2,
        resultado,
        zonas_por_alimentador,
    )

    sys.path.insert(0, str(args.deps))
    if args.politica == 'maskable_ppo':
        try:
            from sb3_contrib import MaskablePPO
        except ImportError as exc:
            print(f'ERROR: faltan las dependencias del piloto en {args.deps} ({exc.name}); vea requirements-madrl.txt')
            return 2
    from convertersmartgrid.adaptadores.sistemas_paquete import SistemasError, redes_del_paquete, resumen_de_redes
    try:
        redes, avisos = redes_del_paquete(args.grafo, args.sistemas if args.politica == 'gatv2' else None)
    except SistemasError as exc:
        print(f'ERROR: {exc}')
        return 2
    if args.sistemas is not None and args.politica != 'gatv2':
        # 074:RF-13: MaskablePPO aprende el espacio de acciones de una red; con varias no se puede.
        avisos.append('con maskable_ppo solo la red del proyecto elegido')
    for aviso in avisos:
        print(f'Sistemas: {aviso}')
    grafo = redes[0].grafo
    zonas = zonas_por_alimentador(grafo)                            # 074:RF-11: un agente por alimentador
    if not zonas:
        print('ERROR: el grafo no tiene ninguna fuente')
        return 2
    parametros = _parametros_obras(args)
    factor_valle = _factor_valle(args)
    plano = EntornoPlano(EntornoObras(grafo, zonas, parametros, factor_valle=factor_valle, por_fases=args.por_fases))
    usadas, planos = [redes[0]], [plano]
    for red in redes[1:]:
        z = zonas_por_alimentador(red.grafo)
        if not z:
            print(f'Sistemas: {red.seudonimo} sin ninguna fuente; no entra')
            continue
        usadas.append(red)
        planos.append(EntornoPlano(EntornoObras(red.grafo, z, _parametros_obras(args, red),
                                                factor_valle=_factor_valle(args, red), por_fases=args.por_fases)))
    curva: list[float] = []
    extra: dict = {}
    if args.regulatorio is not None:
        # 114:RF-131: la orden de Colab pasa siempre la carpeta; un paquete sin el dataset entrena como antes.
        from convertersmartgrid.aplicacion.dataset_regulatorio import retraso_del_paquete
        extra['retraso_obras'] = retraso_del_paquete(args.regulatorio)
        _decir_retraso(extra['retraso_obras'])
    por_anios = None
    if args.rollouts_por_anios:
        por_anios, extra['rollouts_por_anios'] = _planos_por_anio(args, grafo, zonas, parametros, factor_valle,
                                                                  extra.get('retraso_obras'))
    de_los_planos = [por_anios or plano, *planos[1:]]
    if len(planos) > 1:
        from convertersmartgrid.adaptadores.madrl_politica import PlanosPorEpisodio
        de_entrenamiento = PlanosPorEpisodio(de_los_planos, args.semilla)
        print(f'Sistemas: {len(planos)} redes; cada episodio juega una elegida con la semilla')
    else:
        de_entrenamiento = de_los_planos[0]
    if args.pide is not None:
        # 113:RF-125 a RF-127: la orden pasa siempre la carpeta; sin ella, el guion lo dice y entrena como antes.
        from convertersmartgrid.adaptadores.madrl_pide import lineas_del_pide, lo_del_pide_del_paquete
        extra['pide'] = lo_del_pide_del_paquete(args.pide)
        for linea in lineas_del_pide(extra['pide']):
            print(linea)

    def entrenar():
        if args.politica == 'gatv2':
            from convertersmartgrid.adaptadores.madrl_politica import (
                Entrenamiento,
                crear_politica,
                entrenar_ppo,
                preentrenar_coordinador,
                preentrenar_por_imitacion,
            )

            ajustes = {k: getattr(args, k) for k in HIPERPARAMETROS if getattr(args, k, None) is not None}
            politica = crear_politica(args.ocultas, args.cabezas)
            if args.demostraciones is not None:
                # 114:RF-124: primero qué clase de obra eligen las carteras de PIDE (el coordinador); luego, qué obra
                # eligió la escalera de cada red (RF-56); luego PPO.
                from convertersmartgrid.adaptadores.madrl_pide import leer_demostraciones_coordinador, prior_de_tipos
                filas, avisos_c = leer_demostraciones_coordinador(args.demostraciones)
                for aviso in avisos_c:
                    print(f'Coordinador: {aviso}')
                reparto, cuenta_c = prior_de_tipos(filas)
                if reparto:
                    politica, coordinador = preentrenar_coordinador(planos, reparto, politica,
                                                                    epocas=args.epocas_coordinador,
                                                                    semilla=args.semilla, dispositivo=args.dispositivo)
                    extra['coordinador'] = {**cuenta_c, **coordinador}
                    print(f"Coordinador: {cuenta(cuenta_c['demostraciones'], 'demostración', 'demostraciones')} de "
                          f"carteras de PIDE en {cuenta(coordinador['redes'], 'red', 'redes')}; reparto "
                          + ', '.join(f'{t} {v:.0%}' for t, v in reparto.items()))
                elif filas:
                    print('Coordinador: ninguna familia de las carteras tiene escalón en el entorno; no enseña')
            # 114:RF-56: primero imita lo que eligió la escalera y midió DIgSILENT en cada red; luego PPO lo afina.
            imitacion = {'demostraciones': 0, 'pasos': 0, 'fuera': 0, 'redes': []}
            for red, plano_red in zip(usadas, planos, strict=True):
                carpeta = None if args.episodios is None else (
                    args.episodios if red.principal else red.episodios(args.episodios.name))
                if carpeta is None:
                    continue
                nombre = 'el proyecto elegido' if red.principal else f'el sistema {red.seudonimo}'
                if not carpeta.is_dir():
                    # 113:RF-90: la orden de Colab pasa siempre la carpeta del paquete; un paquete sin episodios entrena
                    # solo con PPO, como antes, en vez de fallar.
                    print(f'Imitación: sin episodios de {nombre}')
                    continue
                demos, avisos_i = demostraciones(carpeta)
                for aviso in avisos_i:
                    print(f'Imitación: {aviso}')
                if not demos:
                    print(f'Imitación: ningún episodio de {nombre} con obra medida por DIgSILENT')
                    continue
                politica, hecha = preentrenar_por_imitacion(plano_red, demos, politica, epocas=args.epocas_imitacion,
                                                            semilla=args.semilla, dispositivo=args.dispositivo)
                for clave in ('demostraciones', 'pasos', 'fuera'):
                    imitacion[clave] += hecha[clave]
                imitacion['redes'].append({'seudonimo': red.seudonimo, **hecha})
            if imitacion['redes']:
                extra['imitacion'] = imitacion
                print(f"Imitación: {imitacion['pasos']} pasos de {imitacion['demostraciones']} episodios en "
                      f"{cuenta(len(imitacion['redes']), 'red', 'redes')}; {imitacion['fuera']} obras fuera del entorno")
            elif args.episodios is not None:
                print('Imitación: ninguna red con episodios de la escalera; solo PPO')
            politica, retornos = entrenar_ppo(de_entrenamiento,
                                              Entrenamiento(iteraciones=args.iteraciones, semilla=args.semilla,
                                                            **ajustes), politica=politica,
                                              dispositivo=args.dispositivo, metricas=args.metricas)
            curva.extend(retornos)          # 113:RF-50: la curva de aprendizaje queda para el estudio de Colab
            return politica
        modelo = MaskablePPO('MlpPolicy', _entorno_gym(plano), n_steps=64, batch_size=32, seed=args.semilla,
                             device=args.dispositivo, verbose=0)
        modelo.learn(args.pasos)
        return modelo

    if args.dispositivo == 'cuda':
        from convertersmartgrid.aplicacion.trabajadores_ml import turno_gpu

        with turno_gpu('madrl_entrenar'):
            modelo = entrenar()
    else:
        print('Aviso: en cpu solo se comprueba el montaje; esto no es una medida del piloto.')
        modelo = entrenar()
    if args.politica == 'gatv2':
        from convertersmartgrid.adaptadores.madrl_politica import evaluar_politica

        aprendido = {**evaluar_politica(plano, modelo), 'mejor': getattr(modelo, 'mejor', None)}
        if len(planos) > 1:
            # 114:RF-123: la política en cada red con que se entrenó, no solo en la del proyecto elegido.
            veces = de_entrenamiento.eleccion.veces
            aprendido['sistemas'] = [{**r, **{k: evaluar_politica(pl, modelo)[k] for k in ('en_norma', 'costo')}}
                                     for r, pl in zip(resumen_de_redes(usadas, veces), planos, strict=True)]
    else:
        obs, fin = plano.reiniciar(), False
        while not fin:
            accion, _ = modelo.predict(obs, action_masks=plano.mascara(), deterministic=True)
            obs, _r, fin = plano.paso(int(accion))
        aprendido = resultado(plano.e, 'maskable_ppo', args.pasos)
    if curva:
        aprendido = {**aprendido, 'curva': [round(float(x), 4) for x in curva]}
    if por_anios is not None:
        # 114:RF-143: lo sorteado en el entrenamiento: años jugados, episodios con alguna aprobada tarde, redes formadas.
        extra['rollouts_por_anios'] = {'usado': True, **por_anios.resumen()}
        r_anios = extra['rollouts_por_anios']
        print(f"Por años: {r_anios['episodios']} episodios en {r_anios['redes_formadas']} redes de año; "
              f"{r_anios['con_retraso']} con alguna aprobada tarde ({r_anios['obras_tarde']} obras)")
        aprendido = {**aprendido, 'rollouts_por_anios': r_anios}
    salida = {**comparar_controles(grafo, zonas, parametros, factor_valle=factor_valle, por_fases=args.por_fases,
                                   medir_nsga2=lambda e: control_nsga2(e, generaciones=args.generaciones_nsga2)),
              args.politica: aprendido,
              'multiplicadores': plano.e.lagrange.multiplicadores, 'dispositivo': args.dispositivo,
              **({'retraso_obras': extra['retraso_obras']} if 'retraso_obras' in extra else {}),
              **({'pide': extra['pide']} if 'pide' in extra else {})}
    for clave in ('escalera', 'nsga2', args.politica):
        c = salida[clave]
        print(f"{clave}: en norma {c['en_norma']}, costo {c['costo']:.1f}, mínima {c['vm_min']:.4f} p.u., {cuenta(len(c['obras']), 'obra', 'obras')}")
    if args.modelo_salida:
        # 114:RF-122, RF-123: todas las redes con que aprendió; la puerta no da por «no vista» ninguna de ellas.
        vistas = [(args.grafo.name if r.principal else f'{r.seudonimo}/grafo.json', r.grafo) for r in usadas]
        guardar_modelo(args.modelo_salida, modelo, parametros, vistas, semilla=args.semilla,
                       iteraciones=args.iteraciones, dispositivo=args.dispositivo, factor_valle=factor_valle, **extra)
        print(f'Modelo para la puerta: {args.modelo_salida}')
    if args.salida:
        args.salida.write_text(json.dumps(salida, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python
"""Entrena el oráculo PINN/GNN del gemelo digital en su propio proceso (spec 024, T11).

La web lo lanza tras el aprendizaje activo: si el entrenamiento se queda sin memoria o
el driver de la GPU falla, cae este proceso y no la web (IN191–TA295, 2026-10-22: la web
se cayó entrenando dentro de su proceso). Reentrena solo si toca (RF-39) o, con
``--forzar``, siempre; promueve si pasa las puertas (RF-16, RF-42).

    python tools/digital_twin_entrenar.py --output-json entrenamiento.json [--raiz carpeta]

Con ``--evaluar`` no entrena: dice cuánto se apartan de DIgSILENT el modelo promovido y la
física sola en cada episodio, con la media de entrenamiento, validación y prueba (RF-74).
Con ``--reproducir VERSION`` vuelve a entrenar ese modelo con su manifiesto y dice si su error
difiere menos de 10⁻⁵ p.u. (spec 027, RF-9). Con ``--deriva`` no entrena: dice por familia los
episodios nuevos y fuera de dominio y si conviene reentrenar (spec 027, RF-22 y RF-23). Con
``--curva`` dice los episodios de cada sistema frente a los 30/10/10 y, si los tiene, su curva de
aprendizaje (spec 027, RF-53). Con ``--buscar`` busca antes los hiperparámetros
(TPE y poda, solo en validación, con ``--ensayos`` y ``--limite-s``), guarda los ensayos y entrena
con los elegidos (spec 027, RF-7). Con ``--ablaciones CONTRATO`` compara física pura, red sin término
físico, híbrido y PowerFlowNet sobre las mismas particiones y no promueve nada (spec 045, RF-8); si el contrato
declara ``politica.redes_de_prueba`` (prefijos de huella de red), esas redes son la prueba (045:RF-18).

Colab (spec 113, RF-59 a RF-61; orden del usuario del 2026-11-28: «el entrenamiento tiene que ser uno solo completo»):

    python tools/digital_twin_entrenar.py --preparar-colab CARPETA --output-json preparar.json [--raiz búfer]
    python tools/digital_twin_entrenar.py --solo-entrenar DATOS --salida CARPETA --semilla 11 --output-json resumen.json
    python tools/digital_twin_entrenar.py --examinar-colab CARPETA --output-json examen.json [--raiz búfer]

``--preparar-colab`` deja en CARPETA, sin GPU, los episodios de entrenamiento, validación y calibración del reparto de
siempre con seudónimos (la prueba y la sal se quedan aquí); ``--solo-entrenar`` ajusta en Colab desde la carpeta
``datos`` del paquete y deja el candidato en ``--salida`` sin registrar ni promover; ``--examinar-colab`` es la puerta
local: las mismas puertas que un candidato de aquí, con la prueba del búfer de este equipo. Con ``--solo-entrenar``,
``--lote N``, ``--normalizar-objetivo``, ``--peso-adaptativo`` y ``--arquitectura csg2`` cambian la configuración del
paquete (082:RF-38): grafos por paso, objetivo normalizado, peso de la física de Wang, Teng y Perdikaris (2021) y los
rasgos eléctricos de los catálogos; los que no se dan quedan como en el paquete. ``--muestra alimentador`` (082:RF-63)
entrena con cada alimentador de cada episodio, cortado en la barra de su SET, en vez del sistema entero.
``--arquitectura csg3f`` es la PINN por fases (082:RF-69 a RF-79): con ``--preparar-colab`` el paquete lleva también
los episodios desequilibrados con las tensiones de cada fase, y solo se entrena como ``csg3f`` (RF-78).

Códigos de salida: 0 hecho (entrenado o no hacía falta), 2 sin PyTorch, 3 sin GPU CUDA (el informe lo dice con
``sin_gpu`` y su motivo: el gemelo nunca entrena en la CPU), 1 error.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
import sys
import traceback
from pathlib import Path
if str(Path(__file__).resolve().parent) not in sys.path:  # ``_plural``, también cargado suelto (086:RF-110)
    sys.path.append(str(Path(__file__).resolve().parent))
from _plural import cuenta  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
if str(REPO / 'src') not in sys.path:
    # 043:RF-5: la reapertura en otro proceso ha de abrir el mismo código que entrenó, también en un worktree.
    sys.path.insert(0, str(REPO / 'src'))


# Auditoría D.2 (2026-11-24): una sola copia, en convertersmartgrid.dominio.util.avisar.
def _log(mensaje: str) -> None:
    from convertersmartgrid.dominio.util import avisar
    avisar(mensaje)


def _reabrir(carpeta: Path) -> int:
    """La última línea es el JSON que lee ``reabrir_en_subproceso``; un fallo también la deja."""
    from convertersmartgrid.aplicacion.trabajadores_ml import fallo, turno_gpu

    try:
        from convertersmartgrid.adaptadores.digital_twin.oraculo import verificar_reapertura

        with turno_gpu('pinn-reapertura'):
            resultado = verificar_reapertura(carpeta)
    except Exception as exc:  # noqa: BLE001 - un artefacto ilegible es un resultado, no un cuelgue
        resultado = {**fallo(exc), 'ok': False}
    print(json.dumps(resultado, ensure_ascii=True))
    return 0 if resultado.get('ok') else 2


def _sin_gpu(salida: Path, exc: Exception) -> int:
    """086:RF-129: el informe sin GPU, con su motivo y el código 3; la web hace fallar el trabajo con ese motivo."""
    motivo = str(exc) or 'no hay GPU CUDA: el gemelo no entrena en la CPU'
    salida.write_text(json.dumps({'entrenado': False, 'sin_gpu': True, 'motivo': motivo, 'error': motivo},
                                 ensure_ascii=False), encoding='utf-8')
    _log(f'ERROR: {motivo}')
    return 3


def _preparar_colab(bufer, destino: Path, salida: Path, arquitectura: str | None = None) -> int:
    """113:RF-59: sin GPU ni turno; el informe lleva el reparto completo y se queda aquí, junto al paquete.

    082:RF-78: con ``arquitectura``, la configuración del modelo en uso (o la de siempre) con esa arquitectura: un paquete
    ``csg3f`` lleva los episodios desequilibrados con sus fases."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo
    from convertersmartgrid.aplicacion import entrenamiento_remoto as er

    sal = er.sal_colab()
    cfg = None
    if arquitectura:
        actual = oraculo.cargar(bufer, ranura=oraculo.ranura_de(arquitectura))      # 082:RF-106: la de su ranura
        base = actual.cfg if actual else oraculo.Entrenamiento()
        cfg = oraculo.Entrenamiento(**{**base.__dict__, 'arquitectura': arquitectura})
    try:
        r = oraculo.preparar_colab(bufer, destino, seudonimo=lambda v: er.grafo_sin_nombres(v, sal), cfg=cfg, log=_log)
    except ValueError as exc:
        r = {'preparado': False, 'error': str(exc)}
    salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
    return 0 if r.get('preparado') else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Entrena el oráculo PINN/GNN del gemelo digital en su '
                                            'propio proceso (spec 024)')
    p.add_argument('--output-json', help='Informe del entrenamiento; obligatorio salvo con --reabrir-candidato')
    p.add_argument('--raiz', type=Path, help='Búfer del gemelo (por defecto, el de la web)')
    p.add_argument('--forzar', action='store_true', help='Entrenar aunque no haya episodios nuevos')
    p.add_argument('--sin-publicar', action='store_true', help='Registrar el candidato para un ciclo conjunto sin cambiar el modelo en uso (050:RF-7)')
    p.add_argument('--minimo', type=int, default=10, help='Episodios nuevos para reentrenar')
    p.add_argument('--evaluar', action='store_true',
                   help='No entrenar: comparar el modelo promovido y la física con DIgSILENT')
    p.add_argument('--buscar', action='store_true',
                   help='Buscar hiperparámetros (Optuna, solo en validación) y entrenar con ellos (027:RF-7)')
    p.add_argument('--ensayos', type=int, default=20, help='Ensayos de la búsqueda')
    p.add_argument('--limite-s', type=float, default=1800.0, help='Tope de seguridad en segundos: si vence antes de los ensayos, la búsqueda se para sin elegir (027:RF-70)')
    p.add_argument('--sistema', metavar='RED',
                   help='Entrenar y evaluar solo con ese sistema (huella de su red, de --curva; 027:RF-68)')
    p.add_argument('--curva', action='store_true',
                   help='No promover: episodios por sistema (30/10/10) y su curva de aprendizaje (027:RF-53)')
    p.add_argument('--deriva', action='store_true',
                   help='No entrenar: deriva por familia y si conviene reentrenar (027:RF-22, RF-23)')
    p.add_argument('--reproducir', metavar='VERSION',
                   help='Reentrenar un modelo con su manifiesto y comparar su error (027:RF-9)')
    p.add_argument('--ablaciones', type=Path, metavar='CONTRATO',
                   help='No promover: comparar las físicas con un contrato ExperimentoSpec (045:RF-8); su '
                        'politica.redes_de_prueba declara las redes de prueba (045:RF-18)')
    p.add_argument('--reabrir-candidato', type=Path, metavar='CARPETA',
                   help='No entrenar: reabrir este candidato y comprobar que predice lo mismo (043:RF-5)')
    p.add_argument('--preparar-colab', type=Path, metavar='CARPETA',
                   help='Sin GPU: deja en CARPETA (vacía) los episodios para Colab, con seudónimos y sin la prueba (113:RF-59)')
    p.add_argument('--solo-entrenar', type=Path, metavar='DATOS',
                   help='En Colab: ajusta desde la carpeta datos del paquete, sin prueba ni promoción (113:RF-60)')
    p.add_argument('--salida', type=Path, help='Con --solo-entrenar: carpeta del candidato, aparte del búfer')
    p.add_argument('--semilla', type=int, help='Con --solo-entrenar: semilla del primer miembro')
    p.add_argument('--epocas', type=int, help='Con --solo-entrenar: épocas máximas (por defecto, las del paquete)')
    p.add_argument('--lote', type=int, help='Con --solo-entrenar: grafos por paso del optimizador (082:RF-33)')
    p.add_argument('--normalizar-objetivo', action='store_true',
                   help='Con --solo-entrenar: el término de datos dividido por la varianza de V − V_física (082:RF-34)')
    p.add_argument('--peso-adaptativo', action='store_true',
                   help='Con --solo-entrenar: el peso de la física de Wang, Teng y Perdikaris, 2021 (082:RF-36)')
    p.add_argument('--arquitectura', choices=('csg', 'csg2', 'powerflownet', 'csg3f'),
                   help='Con --solo-entrenar: la de la red; csg2 con los rasgos de los catálogos (082:RF-39, RF-40); '
                        'csg3f por fases, también con --preparar-colab (082:RF-69 a RF-79)')
    p.add_argument('--muestra', choices=('sistema', 'alimentador'),
                   help='Con --solo-entrenar: cada episodio entero o cada alimentador cortado en su SET (082:RF-63)')
    p.add_argument('--examinar-colab', type=Path, metavar='CARPETA',
                   help='Puerta local de un candidato de Colab: las puertas de siempre con la prueba de aquí (113:RF-61)')
    args = p.parse_args(argv)
    if args.reabrir_candidato:
        return _reabrir(args.reabrir_candidato)
    if not args.output_json:
        p.error('indique --output-json')
    salida = Path(args.output_json)
    if args.solo_entrenar and not args.salida:
        p.error('--solo-entrenar pide --salida')

    from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios

    if args.preparar_colab:
        return _preparar_colab(BuferEpisodios(args.raiz), args.preparar_colab, salida, args.arquitectura)

    from convertersmartgrid.aplicacion.training_coordinator import SinGPU

    try:
        from convertersmartgrid.adaptadores.digital_twin import oraculo
        oraculo.dispositivo()
    except ImportError as exc:
        salida.write_text(json.dumps({'entrenado': False, 'motivo': str(exc)}, ensure_ascii=False),
                          encoding='utf-8')
        print(f'ERROR: {exc}')
        return 2
    except SinGPU as exc:
        # 086:RF-129 (amplía 024:RF-39): solo se capturaba ``ImportError``; sin GPU el proceso salía sin informe y la
        # web decía «terminó con el código 1 sin informe». Ahora el informe dice el motivo.
        return _sin_gpu(salida, exc)
    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo
    from convertersmartgrid.aplicacion.trabajadores_ml import turno_gpu

    registro = RegistroModelo(almacen.ruta('model_registry'))                 # 043:RF-1
    bufer = BuferEpisodios(args.raiz)
    colab = bool(args.solo_entrenar or args.examinar_colab)
    if (not (args.evaluar or args.deriva) or args.curva) and not colab:
        # 026: la GPU de 8 GB la comparte con Ollama, que retiene su modelo tras responder.
        from convertersmartgrid.aplicacion.asistente.ollama import liberar_gpu_para_entrenar

        liberar_gpu_para_entrenar()
    try:
        entrena = not (args.evaluar or args.deriva) or args.curva
        # 071:RF-7: el mismo turno que los demás entrenamientos; ocupado, no entrena y lo dice.
        with (turno_gpu('pinn-gemelo') if entrena else nullcontext()):
            if args.curva:
                from convertersmartgrid.adaptadores.digital_twin.buffer import Consulta
                from convertersmartgrid.adaptadores.digital_twin.curva import informe

                muestras, ids = oraculo._muestras(bufer, Consulta())
                r = informe(muestras, ids, log=_log)
                for f in r['sistemas']:
                    c = f.get('curva')
                    print(f"red {f['red']} ({f['nodos']} nodos): {f['entrenamiento']}/{f['validacion']}/{f['prueba']}"
                          + (f"; faltan {f['faltan']}" if not f['suficiente'] else '')
                          + (f"; mejora con un 20 % más: {c['mejora_ultimo_20pct']:.1%}"
                             f" ({'convergido' if c['convergido'] else 'inestable' if c.get('inestable') else 'hacen falta más'})"
                             if c else ''))
                salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
                return 0
            if args.deriva:
                r = oraculo.deriva_por_familia(bufer)
                for m in r['motivos'] or ['sin deriva: no hace falta reentrenar']:
                    print(m)
                salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
                return 0
            if args.solo_entrenar:
                # 113:RF-60: en Colab no hay búfer ni registro: el candidato queda en su carpeta de salida.
                # 082:RF-38: solo lo que se pide; lo demás queda como en el paquete.
                ajustes = {k: v for k, v in (('lote', args.lote),
                                             ('normalizar_objetivo', args.normalizar_objetivo or None),
                                             ('peso_adaptativo', args.peso_adaptativo or None),
                                             ('arquitectura', args.arquitectura),
                                             ('muestra', args.muestra)) if v is not None}
                r = oraculo.entrenar_colab(args.solo_entrenar, args.salida, semilla=args.semilla, epocas=args.epocas,
                                           log=_log, ajustes=ajustes)
                salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
                return 0
            if args.examinar_colab:
                r = oraculo.examinar_colab(bufer, args.examinar_colab, log=_log, registro=registro,
                                           publicar_individual=not args.sin_publicar)
                salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
                _log(f"Examen del candidato de Colab: {'promovido' if r.get('promovido') else r.get('motivo') or r.get('fallos')}")
                return 0 if r.get('entrenado') or r.get('status') == 'RECHAZADO' else 1
            if args.ablaciones:
                from convertersmartgrid.adaptadores.digital_twin.benchmark_fisico import (
                    comparar_fisicas,
                    particiones_del_contrato,
                )
                from convertersmartgrid.aplicacion.experimentos import cargar_experimento

                experimento = cargar_experimento(args.ablaciones)
                # 045:RF-18: el contrato puede declarar sus redes de prueba (``politica.redes_de_prueba``).
                r = comparar_fisicas(experimento, particiones_del_contrato(experimento, bufer), bufer=bufer, log=_log)
                salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
                return 0 if r['completo'] else 2
            if args.reproducir:
                r = oraculo.reproducir(bufer, args.reproducir, log=_log)
                print(f"{r['version']}: original {r['mae_original']}, reproducido {r['mae_reproducido']}, "
                      f"diferencia {r['diferencia']:.2e} ({'reproducible' if r['reproducible'] else 'NO reproducible'})")
                salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
                return 0 if r['reproducible'] else 1
            if args.evaluar:
                r = oraculo.evaluar(bufer)
                for parte, d in r['por_particion'].items():
                    modelo = f", modelo {d['mae_modelo']:.5f}" if 'mae_modelo' in d else ''
                    print(f"{parte}: {cuenta(d['episodios'], 'episodio', 'episodios')}, física {d['mae_fisica']:.5f} p.u.{modelo}")
                salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
                return 0
            if args.buscar:
                from convertersmartgrid.adaptadores.digital_twin.buffer import Consulta
                from convertersmartgrid.adaptadores.digital_twin.hiperparametros import buscar

                muestras, _ids = oraculo._muestras(bufer, Consulta())
                b = buscar(muestras, ensayos=args.ensayos, limite_s=args.limite_s,
                           destino=oraculo._raiz_modelos(bufer) / 'busquedas', log=_log)
                _log(f"Búsqueda: mejor ensayo {b['mejor']['numero']} con {b['mejor']['mae_validacion']:.3e} p.u. "
                     f"en validación; ensayos en {b.get('ruta')}")
                r = {**oraculo.entrenar(bufer, cfg=oraculo.Entrenamiento(**b['cfg']), log=_log, registro=registro,
                                        publicar_individual=not args.sin_publicar), 'busqueda': b}
            elif args.forzar or args.sistema:
                r = oraculo.entrenar(bufer, log=_log, sistema=args.sistema, registro=registro,
                                    publicar_individual=not args.sin_publicar)
            else:
                r = oraculo.entrenar_si_toca(bufer, minimo=args.minimo, log=_log, registro=registro,
                                            publicar_individual=not args.sin_publicar)
        codigo = 0
    except SinGPU as exc:
        return _sin_gpu(salida, exc)                                            # 086:RF-129, también a media corrida
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito
        r, codigo = {'entrenado': False, 'error': repr(exc), 'traza': traceback.format_exc()}, 1
    salida.write_text(json.dumps(r, ensure_ascii=False, default=str), encoding='utf-8')
    _log(f"Entrenamiento: {r.get('motivo') or ('promovido' if r.get('promovido') else r.get('fallos') or r.get('error'))}")
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

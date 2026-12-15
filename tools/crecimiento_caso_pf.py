#!/usr/bin/env python
"""Aplica la tasa de crecimiento a la demanda de un caso de estudio de DIgSILENT y comprueba que converge (004:RF-125).

Planeamiento general (usuario, 10-12): en el caso con las cargas del bloque, «recalibrar con la tasa de crecimiento,
conectar su carga y la convergencia, nada más»; todas las cargas existentes × (1 + tasa), «sin mezclar el PIDE»: no
crea carpetas de años ni casos, y no toca ningún otro caso.

Multiplica el ``scale0`` de cada carga (``ElmLod``) de los alimentadores del caso: la calibración deja la potencia de
las escaladas en ``scale0`` y la de las fijas en ``plini`` con ``scale0`` 1, así que el producto crece por igual en P y
en Q. Las cargas nuevas del bloque (``--sin-escalar``, sus nombres) no se escalan: entran con la potencia del libro.
Escribe solo en el escenario de operación activo del caso; sin escenario activo no escribe nada, porque lo escrito
iría a la red y cambiaría todos los casos. Antes de escribir deja en ``--output-json`` el ``scale0`` de cada carga,
y con ``--deshacer`` lo restituye. Corre el flujo de carga de DIgSILENT antes y después.

    python tools/crecimiento_caso_pf.py --proyecto P --caso "Con proyecto" --factor 1.07 --output-json informe.json

Códigos de salida: 0 bien, 1 el flujo no converge tras escalar, 2 error de datos, 3 sin la API de DIgSILENT.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

#: Marca del informe: una segunda pasada con el mismo factor no vuelve a escalar.
ESQUEMA = 'convertersmartgrid-crecimiento-caso-v1'


def _flujo(app) -> dict:
    """El flujo de carga del caso activo: si converge y la P total de las cargas, según DIgSILENT."""
    ldf = app.GetFromStudyCase('ComLdf')
    rc = ldf.Execute() if ldf is not None else None
    cargas = app.GetCalcRelevantObjects('*.ElmLod') or []
    p = 0.0
    sin_resultado = []
    for c in cargas:
        try:
            p += float(c.GetAttribute('m:Psum:bus1') or 0.0)
        except Exception:                                                     # noqa: BLE001 - sin resultado
            # Una carga sin resultado (fuera de servicio o sin flujo) no suma, pero se dice: una P total que calla las
            # que no leyó parecería un crecimiento menor del pedido.
            sin_resultado.append(str(getattr(c, 'loc_name', '?')))
    return {'converge': rc == 0, 'codigo': rc, 'p_cargas_mw': round(p, 4), 'n_cargas': len(cargas),
            'sin_resultado': sin_resultado}


def _caso(app, nombre: str):
    carpeta = app.GetProjectFolder('study')
    for caso in (carpeta.GetContents('*.IntCase', 1) if carpeta is not None else []):
        if caso.loc_name == nombre:
            return caso
    return None


def _energizada(c) -> bool:
    """004:RF-126: ``True`` si la carga tiene tensión en el último flujo (``IsEnergized`` de DIgSILENT); sin el método, sí."""
    try:
        return bool(c.IsEnergized())
    except AttributeError:
        return True


def ya_escalado(cargas, anterior: dict | None, factor: float) -> int:
    """004:RF-125: cuántas cargas tienen ya su ``scale0`` de antes × factor según el informe anterior (0 si alguna no).

    El caso «Cargas nuevas» se vuelve a crear desde «Sin proyecto» cada vez que se aplica el bloque (025:RF-61): un
    informe anterior no basta para saltarlo; lo dice lo que hay ahora en DIgSILENT."""
    guardados = (anterior or {}).get('scale0') or {}
    if not guardados or (anterior or {}).get('factor') != factor:
        return 0
    vistas = 0
    for c in cargas:
        antes = guardados.get(c.GetFullName())
        if antes is None:
            continue
        if abs(float(c.scale0) - float(antes) * factor) > 1e-9 * max(1.0, abs(float(antes) * factor)):
            return 0
        vistas += 1
    return vistas


def fijas_de_los_planes(rutas) -> set[str]:
    """004:RF-127: las cargas de las fijas de los planes de la calibración: las de sus SED (``clientes``), que la
    calibración escribe con escala 1 y no crecen con la tasa."""
    out: set[str] = set()
    for ruta in rutas or []:
        try:
            plan = json.loads(Path(ruta).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        out |= {str(c.get('sed')).strip() for c in plan.get('clientes') or [] if str(c.get('sed') or '').strip()}
    return out


def escalar(app, proyecto: str, caso: str, factor: float, sin_escalar: set[str], previo: dict | None, *,
            anterior: dict | None = None) -> tuple[dict, int]:
    # Como los demás guiones (005:RF-16): el proyecto en la carpeta de importación. Recorrer todo el usuario con
    # ``GetContents('*.IntPrj', 1)`` cerró DIgSILENT (0xC0000409) en la sonda de Pisco(1) del 10-12.
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto, nombre_de_perfil

    if activar_proyecto(app, proyecto, nombre_de_perfil()) is None:
        return {'error': f'no está el proyecto {proyecto}'}, 2
    objeto = _caso(app, caso)
    if objeto is None:
        return {'error': f'{proyecto} no tiene el caso «{caso}»'}, 2
    objeto.Activate()
    escenario = app.GetActiveScenario()
    if escenario is None:
        return {'error': f'el caso «{caso}» no tiene escenario de operación activo: lo escrito iría a la red y cambiaría '
                         'todos los casos; no se escribe nada'}, 2
    informe = {'schema': ESQUEMA, 'proyecto': proyecto, 'caso': caso, 'escenario': escenario.loc_name,
               'factor': factor, 'fecha': time.strftime('%Y-%m-%dT%H:%M:%S'), 'antes': _flujo(app)}
    cargas = [c for c in app.GetCalcRelevantObjects('*.ElmLod') or [] if c.loc_name not in sin_escalar]
    if previo is None:
        # 004:RF-126: los alimentadores fuera de servicio (sin medición, su cabecera abierta, 022:RF-112) no crecen: sus
        # cargas no tienen tensión tras el flujo de «antes». Pisco(1) (11-12): AL107 y SI114 crecían ×1,07.
        sin_tension = [c for c in cargas if not _energizada(c)]
        if sin_tension:
            cargas = [c for c in cargas if _energizada(c)]
            informe['sin_tension'] = len(sin_tension)
        hechas = ya_escalado(cargas, anterior, factor)
        if hechas:
            return {**(anterior or {}), 'ya_escalado': hechas}, 0
    if previo is not None:                                                    # --deshacer
        guardados = previo.get('scale0') or {}
        for c in cargas:
            if c.GetFullName() in guardados:
                c.scale0 = float(guardados[c.GetFullName()])
        informe['deshecho'] = len(guardados)
    else:
        informe['scale0'] = {c.GetFullName(): float(c.scale0) for c in cargas}
        informe['sin_escalar'] = sorted(c.loc_name for c in app.GetCalcRelevantObjects('*.ElmLod') or []
                                        if c.loc_name in sin_escalar)
        for c in cargas:
            c.scale0 = float(c.scale0) * factor
        informe['escaladas'] = len(cargas)
    escenario.Save()
    informe['despues'] = _flujo(app)
    return informe, 0 if informe['despues']['converge'] else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Aplica la tasa de crecimiento a las cargas de un caso de DIgSILENT y '
                                            'comprueba la convergencia (planeamiento general).')
    p.add_argument('--proyecto', required=True)
    p.add_argument('--caso', required=True, help='El caso de estudio con las cargas del bloque')
    p.add_argument('--factor', type=float, required=True, help='1 + tasa, p. ej. 1.07')
    p.add_argument('--sin-escalar', type=Path, help='JSON con la lista de nombres de las cargas del bloque')
    p.add_argument('--output-json', type=Path, required=True)
    p.add_argument('--deshacer', type=Path, help='El informe de una pasada anterior: restituye su scale0')
    p.add_argument('--planes-calibracion', type=Path, nargs='*', default=[],
                   help='Los planes de la calibración del caso: sus fijas no se escalan y, si alguno ya lleva su '
                        'crecimiento, no se escala otra vez')
    p.add_argument('--fijas', type=Path, help='JSON con la lista de nombres de las cargas fijas, que no crecen')
    args = p.parse_args(argv)
    # 004:RF-127: la calibración ya puede llevar la tasa en la máxima y en las fijas (``crecimiento`` en su plan); escalar
    # el caso después la aplicaría dos veces (LL203 de NA(1), 11-12, se calibró con ``crecimiento: 0.07``).
    for ruta in args.planes_calibracion:
        try:
            tasa = float(json.loads(ruta.read_text(encoding='utf-8')).get('crecimiento') or 0.0)
        except (OSError, ValueError) as exc:
            print(f'error: no se puede leer el plan {ruta}: {exc}', flush=True)
            return 2
        if tasa and not args.deshacer:
            print(f'error: la calibración de {ruta.name} ya lleva un crecimiento de {tasa:.2%}: no se escala otra vez.',
                  flush=True)
            return 2
    try:                                           # la consola de Windows (cp1252) no escribe «→» ni «×»
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    except (AttributeError, ValueError):
        pass
    if not 1.0 < args.factor < 2.0 and not args.deshacer:
        print('error: el factor va entre 1 y 2 (1 + tasa).', flush=True)
        return 2
    sin_escalar = set(json.loads(args.sin_escalar.read_text(encoding='utf-8'))) if args.sin_escalar else set()
    # 004:RF-127 (usuario, 2026-12-11): las fijas son fijas y constantes: no crecen con la tasa. Sus cargas son las de sus
    # SED en los planes de la calibración (``clientes``) o las de ``--fijas``; sin ninguna de las dos no se sabe cuáles
    # son y no se escala nada.
    fijas = fijas_de_los_planes(args.planes_calibracion)
    if args.fijas:
        fijas |= set(json.loads(args.fijas.read_text(encoding='utf-8')))
    if not fijas and not args.deshacer:
        print('error: sin los planes de la calibración ni --fijas no se sabe qué cargas son fijas, y las fijas no '
              'crecen: no se escala nada.', flush=True)
        return 2
    sin_escalar |= fijas
    previo = json.loads(args.deshacer.read_text(encoding='utf-8')) if args.deshacer else None
    anterior = None
    if args.output_json.exists() and previo is None:
        anterior = json.loads(args.output_json.read_text(encoding='utf-8'))
    from convertersmartgrid.adaptadores import pf_arnes

    try:
        app = pf_arnes.conectar('crecimiento_caso_pf')
    except pf_arnes.PFNoDisponible as exc:
        print(f'error: {exc}', flush=True)
        return 3
    informe, rc = escalar(app, args.proyecto, args.caso, args.factor, sin_escalar, previo, anterior=anterior)
    if informe.get('ya_escalado'):
        print(f"ya escalado con {args.factor} en «{args.caso}» ({informe['ya_escalado']} cargas): no se repite.",
              flush=True)
        return 0
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding='utf-8')
    if informe.get('error'):
        print(f"error: {informe['error']}", flush=True)
    else:
        a, d = informe['antes'], informe['despues']
        print(f"«{args.caso}» ({informe['escenario']}): {informe.get('escaladas', informe.get('deshecho'))} cargas × "
              f"{args.factor}; P de cargas {a['p_cargas_mw']} → {d['p_cargas_mw']} MW; "
              f"{'converge' if d['converge'] else 'NO converge (código ' + str(d['codigo']) + ')'}", flush=True)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())

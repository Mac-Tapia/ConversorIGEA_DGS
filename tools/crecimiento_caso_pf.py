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

Con ``--tasa`` y ``--calibraciones`` (004:RF-158) cada alimentador lleva su propio factor, el que hace crecer su
cabecera la tasa pedida con las fijas quietas, y solo se escalan sus cargas escaladas: «Sin proyecto» queda con lo
medido y el crecimiento va en «Cargas nuevas» y «Con proyecto».

    python tools/crecimiento_caso_pf.py --proyecto P --caso "Cargas nuevas" --tasa 0.05 --calibraciones workspace.json \
        --output-json informe.json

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


def _factor_de(factor, nombre: str) -> float:
    """El factor de una carga: el mismo para todas o el suyo (004:RF-158)."""
    return float(factor[nombre]) if isinstance(factor, dict) else float(factor)


def ya_escalado(cargas, anterior: dict | None, factor) -> int:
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
        esperado = float(antes) * _factor_de((anterior or {}).get('factor_aplicado') or factor, c.loc_name)
        if abs(float(c.scale0) - esperado) > 1e-9 * max(1.0, abs(esperado)):
            return 0
        vistas += 1
    return vistas


def factores_por_alimentador(calibraciones: dict, tasa: float,
                             ya_lleva: dict[str, float] | None = None) -> tuple[dict[str, float], list[str]]:
    """004:RF-158: el factor de cada carga escalada y los alimentadores que no pueden crecer, con su motivo.

    ``calibraciones``: las de un proyecto en ``workspace.json``, hechas sin tasa: ``cabecera`` (lo medido), ``sed`` (lo
    que consume cada carga), ``escrita`` (su base) y ``fijas`` (sus clientes, con su SED). Los clientes fijos no crecen
    (RF-127). Las demás SED sí, tengan o no medición propia (usuario, 2026-12-18: «ese 10 % debe afectar a las escaladas
    con mediciones y sin mediciones»), aunque la medida vaya a escala 1 como una fija. Sin la lista de clientes, fija es
    la de escala 1. Las escaladas toman todo el crecimiento de la cabecera, menos lo que suben las pérdidas, que van con el
    cuadrado de la corriente. Un solo × 1,05 para todas dejaba corto a IC107 (Ica, 2026-12-18): tres cuartos de su
    demanda son fijas y su cabecera habría crecido un 1,1 % en vez del 5 %.

    ``ya_lleva``: la tasa con que se calibró cada alimentador. Pisco y Nasca (12-12) llevaban el 5 % en la calibración:
    pedirles el 10 % es llevarlos a 1,10 de lo medido, no a 1,05 × 1,10.
    """
    factores: dict[str, float] = {}
    sin_crecer: list[str] = []
    pedida = tasa
    for f, c in sorted(calibraciones.items()):
        previa = float((ya_lleva or {}).get(f) or 0.0)
        tasa = (1.0 + pedida) / (1.0 + previa) - 1.0
        if abs(tasa) <= 1e-9:
            sin_crecer.append(f'{f}: su calibración ya lleva el {100 * previa:g} %')
            continue
        sed, base = c.get('sed') or {}, c.get('escrita') or {}
        if c.get('fijas') is not None:
            de_clientes = {str(x.get('sed') or '').strip() for x in c['fijas']}
            escaladas = {s: float(v[0]) for s, v in sed.items() if s in base and s not in de_clientes and float(v[0]) > 0.0}
        else:
            escaladas = {s: float(v[0]) for s, v in sed.items() if s in base
                         and abs(float(v[0]) - float(base[s][0])) > 1e-6 * max(1.0, abs(float(base[s][0])))}
        p_escaladas = sum(escaladas.values())
        cabecera = float((c.get('cabecera') or {}).get('kw') or 0.0)
        if p_escaladas <= 0.0 or cabecera <= 0.0:
            sin_crecer.append(f'{f}: todas sus cargas son fijas, que no crecen')
            continue
        perdidas = max(0.0, cabecera - sum(float(v[0]) for v in sed.values()))
        pedido = cabecera * tasa - perdidas * ((1.0 + tasa) ** 2 - 1.0)
        # Con 0 sobre una calibración que ya llevaba el 5 %, baja: «Sin proyecto» es el estado situacional, lo medido.
        factor = 1.0 + (max(0.0, pedido) if tasa > 0 else min(0.0, pedido)) / p_escaladas
        if factor <= 0.0:
            sin_crecer.append(f'{f}: sus escaladas ({p_escaladas:,.0f} kW) no bastan para quitar el {100 * previa:g} %')
            continue
        if factor >= 2.0:
            # TA124: un cliente fijo es casi toda su demanda; cargarle el 5 % a sus cinco SED pequeñas las multiplicaría.
            sin_crecer.append(f'{f}: sus escaladas ({p_escaladas:,.0f} kW) tendrían que crecer × {factor:.2f} para dar '
                              f'el {100 * tasa:g} % de su cabecera; crecen solo con la tasa')
            factor = 1.0 + tasa
        for s in escaladas:
            if s in factores and abs(factores[s] - factor) > 1e-9:
                raise ValueError(f'la carga {s} está en dos alimentadores con factores distintos')
            factores[s] = factor
    return factores, sin_crecer


#: Pasos de bisección de la parte de la tasa que admite un alimentador: 1/16 de la tasa.
PASOS_TOPE = 4


def poner_lo_que_converge(grupos: dict[str, list], escribir, converge) -> dict[str, float]:
    """004:RF-162: pone la tasa de cada alimentador y devuelve la parte que admite el que no la aguanta entera.

    ``escribir(cargas, parte)`` deja esas cargas con esa parte de su crecimiento; ``converge()`` corre el flujo. Los
    alimentadores van por mitades: con uno o dos que colapsan entre treinta, unos doce flujos en vez de treinta. Ica
    (2026-12-18): IN111, con sus cargas nuevas y sin obras, ya estaba a 0,561 p.u. y con el 10 % el caso entero no
    convergía; los otros 29 sí lo admiten.
    """
    topes: dict[str, float] = {}

    def probar(nombres: list[str]) -> None:
        cargas = [c for n in nombres for c in grupos[n]]
        escribir(cargas, 1.0)
        if converge():
            return
        escribir(cargas, 0.0)
        if len(nombres) > 1:
            mitad = len(nombres) // 2
            probar(nombres[:mitad])
            probar(nombres[mitad:])
            return
        bien, mal = 0.0, 1.0
        for _ in range(PASOS_TOPE):
            parte = (bien + mal) / 2.0
            escribir(cargas, parte)
            bien, mal = (parte, mal) if converge() else (bien, parte)
        escribir(cargas, bien)
        topes[nombres[0]] = bien

    if grupos:
        probar(sorted(grupos))
    return topes


def tasas_de_los_planes(rutas) -> dict[str, float]:
    """004:RF-158: la tasa con que se calibró cada alimentador, de los planes de su última calibración."""
    out: dict[str, float] = {}
    for ruta in rutas or []:
        plan = json.loads(Path(ruta).read_text(encoding='utf-8'))
        out[str(plan.get('feeder') or plan.get('alimentador') or '')] = float(plan.get('crecimiento') or 0.0)
    return out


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


def escalar(app, proyecto: str, caso: str, factor: float | dict[str, float], sin_escalar: set[str], previo: dict | None, *,
            anterior: dict | None = None, alimentador_de: dict[str, str] | None = None) -> tuple[dict, int]:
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
    cargas = [c for c in app.GetCalcRelevantObjects('*.ElmLod') or [] if c.loc_name not in sin_escalar
              and (previo is not None or not isinstance(factor, dict) or c.loc_name in factor)]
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
        if not informe['antes']['converge']:                                  # 004:RF-162
            return {**informe, 'error': f'el caso «{caso}» no converge antes de poner la tasa: no se escribe nada'}, 1
        informe['scale0'] = {c.GetFullName(): float(c.scale0) for c in cargas}
        informe['sin_escalar'] = sorted(c.loc_name for c in app.GetCalcRelevantObjects('*.ElmLod') or []
                                        if c.loc_name in sin_escalar)
        de_antes = {id(c): float(c.scale0) for c in cargas}

        def escribir(unas, parte):
            for c in unas:
                c.scale0 = de_antes[id(c)] * (1.0 + parte * (_factor_de(factor, c.loc_name) - 1.0))

        grupos: dict[str, list] = {}
        for c in cargas:
            grupos.setdefault((alimentador_de or {}).get(c.loc_name, 'todas'), []).append(c)
        topes = poner_lo_que_converge(grupos, escribir, lambda: _flujo(app)['converge'])
        if topes:
            informe['topes'] = topes
            informe['factor_aplicado'] = {
                c.loc_name: 1.0 + topes.get(a, 1.0) * (_factor_de(factor, c.loc_name) - 1.0)
                for a, unas in grupos.items() for c in unas}
        informe['escaladas'] = len(cargas)
    informe['despues'] = _flujo(app)
    if not informe['despues']['converge']:
        # 004:RF-162: antes se guardaba y después se miraba; «Cargas nuevas» de Ica quedó guardado sin converger.
        if previo is None:
            escribir(cargas, 0.0)
            escenario.Save()
        return informe, 1
    escenario.Save()
    return informe, 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Aplica la tasa de crecimiento a las cargas de un caso de DIgSILENT y '
                                            'comprueba la convergencia (planeamiento general).')
    p.add_argument('--proyecto', required=True)
    p.add_argument('--caso', required=True, help='El caso de estudio con las cargas del bloque')
    p.add_argument('--factor', type=float, help='1 + tasa, p. ej. 1.07, el mismo para todas las cargas')
    p.add_argument('--tasa', type=float, help='La tasa de cada cabecera, p. ej. 0.05: un factor por alimentador, con '
                                              '--calibraciones')
    p.add_argument('--calibraciones', type=Path, help='El workspace.json del espacio, con las calibraciones del proyecto')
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
        if tasa and not args.deshacer and args.tasa is None:      # con --tasa se descuenta la que lleve (RF-158)
            print(f'error: la calibración de {ruta.name} ya lleva un crecimiento de {tasa:.2%}: no se escala otra vez.',
                  flush=True)
            return 2
    try:                                           # la consola de Windows (cp1252) no escribe «→» ni «×»
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    except (AttributeError, ValueError):
        pass
    factor: float | dict[str, float] | None = args.factor
    alimentador_de: dict[str, str] = {}
    if args.tasa is not None and not args.deshacer:
        if args.factor is not None or args.calibraciones is None or not 0.0 <= args.tasa < 1.0:
            print('error: --tasa va de 0 a 1, con --calibraciones y sin --factor.', flush=True)
            return 2
        calibraciones = (json.loads(args.calibraciones.read_text(encoding='utf-8')).get('calibraciones') or {}
                         ).get(args.proyecto)
        if not calibraciones:
            print(f'error: {args.calibraciones} no tiene calibraciones de {args.proyecto}.', flush=True)
            return 2
        try:
            factor, sin_crecer = factores_por_alimentador(calibraciones, args.tasa,
                                                          tasas_de_los_planes(args.planes_calibracion))
        except ValueError as exc:
            print(f'error: {exc}', flush=True)
            return 2
        alimentador_de = {s: f for f, c in calibraciones.items() for s in c.get('sed') or {} if s in factor}
        for aviso in sin_crecer:
            print(f'aviso: {aviso}.', flush=True)
    elif not args.deshacer and (factor is None or not 1.0 < factor < 2.0):
        print('error: el factor va entre 1 y 2 (1 + tasa).', flush=True)
        return 2
    sin_escalar = set(json.loads(args.sin_escalar.read_text(encoding='utf-8'))) if args.sin_escalar else set()
    # 004:RF-127 (usuario, 2026-12-11): las fijas son fijas y constantes: no crecen con la tasa. Sus cargas son las de sus
    # SED en los planes de la calibración (``clientes``) o las de ``--fijas``; sin ninguna de las dos no se sabe cuáles
    # son y no se escala nada.
    # Con --tasa, las fijas ya salieron de las calibraciones al hacer los factores.
    fijas = set() if isinstance(factor, dict) else fijas_de_los_planes(args.planes_calibracion)
    if args.fijas:
        fijas |= set(json.loads(args.fijas.read_text(encoding='utf-8')))
    if not fijas and not args.deshacer and not isinstance(factor, dict):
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
    informe, rc = escalar(app, args.proyecto, args.caso, factor, sin_escalar, previo, anterior=anterior,
                          alimentador_de=alimentador_de)
    como = f'{args.factor}' if not isinstance(factor, dict) else f'el factor de su alimentador ({100 * args.tasa:g} %)'
    if informe.get('ya_escalado'):
        print(f"ya escalado con {como} en «{args.caso}» ({informe['ya_escalado']} cargas): no se repite.",
              flush=True)
        return 0
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding='utf-8')
    if informe.get('error'):
        print(f"error: {informe['error']}", flush=True)
    else:
        for f, parte in sorted((informe.get('topes') or {}).items()):
            print(f"aviso: {f} no admite la tasa entera en «{args.caso}»: con ella el flujo no converge; lleva el "
                  f"{100 * parte:.0f} % de ese crecimiento.", flush=True)                                # 004:RF-162
        a, d = informe['antes'], informe['despues']
        print(f"«{args.caso}» ({informe['escenario']}): {informe.get('escaladas', informe.get('deshecho'))} cargas × "
              f"{como}; P de cargas {a['p_cargas_mw']} → {d['p_cargas_mw']} MW; "
              f"{'converge' if d['converge'] else 'NO converge (código ' + str(d['codigo']) + ')'}", flush=True)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())

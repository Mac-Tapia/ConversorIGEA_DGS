#!/usr/bin/env python
"""Escenarios del gemelo digital en una copia del proyecto de DIgSILENT (spec 024, T10).

Copia el proyecto en su carpeta, activa el caso pedido y, para cada escenario (demanda
escalada con el ``ComLdf``, maniobras abiertas y, si la trae, una obra), ejecuta el flujo y devuelve sus
resultados y el grafo eléctrico (nodos con su tensión nominal y su demanda; líneas,
acopladores y transformadores con R, X y corriente nominal), que es lo que la PINN
necesita para la pérdida física (RF-11, RF-40). Cada cambio se devuelve a su valor tras
su escenario y la copia se borra al terminar: el proyecto del operador no se toca.

082:RF-91, RF-92: la N-1 abre interruptores y seccionadores (``maniobras_abiertas``: ``ElmCoup:<nombre>`` o
``StaSwitch:<tramo>``, el interruptor del cubículo del tramo), nunca un tramo sin maniobra; cada obra de la escalera se
construye con ``tools/obras_pf.py`` en una copia propia, que se borra al terminar como la de los demás escenarios.

    python tools/escenarios_pf.py --plan plan.json --output-json escenarios.json

El plan: ``{"project", "folder", "feeders", "case", "escenarios": [{"factor_carga",
"tramos_abiertos", "maniobras_abiertas", "obra"}], "solo_tramos": false, "limite_s": 600, "native_action_context"}``.
Con ``solo_tramos`` devuelve los tramos y las maniobras de los alimentadores y el grafo base, sin simular.

Códigos de salida: 0 hecho, 2 sin proyecto o sin caso, 1 error inesperado, 3 sin API.
"""
from __future__ import annotations

import argparse
import json
import time
import traceback
from pathlib import Path

from cargas_pf import activar_proyecto, clave_pf, flujo_de_carga
from digital_twin_snapshot_pf import CASOS, _caso, _red, caso_nativo, contexto_del_plan, grafo, resultados

from convertersmartgrid.adaptadores.digital_twin.native_snapshot import componentes
from convertersmartgrid.dominio.native_action import native_action_block_report


def _aplicador_de_obras():
    """``obras_pf.aplicar``: la obra se construye con el mismo guion que la escalera, sin copiar su código (082:RF-92)."""
    from obras_pf import aplicar

    return aplicar


def _interruptores(linea) -> list:
    """Los interruptores de los cubículos del tramo (098:RF-11, como ``obras_pf.maniobra_del_tramo``)."""
    return [sw for lado in ('bus1', 'bus2') if (cub := getattr(linea, lado, None)) is not None
            for sw in (cub.GetContents('*.StaSwitch') or [])]


def maniobras_de(app, elms: dict, feeders: list[str], lineas: dict) -> list[str]:
    """082:RF-91: los puntos de maniobra cerrados de los alimentadores: el interruptor del cubículo de cada tramo
    (``StaSwitch:<tramo>``) y sus acopladores (``ElmCoup:<nombre>``). El grafo no lleva los interruptores de cubículo
    (spec 021), así que la matriz los pide aquí."""
    out = {f'StaSwitch:{n}' for n, ln in lineas.items()
           if not int(getattr(ln, 'outserv', 0) or 0) and any(int(getattr(sw, 'on_off', 1) or 0) for sw in _interruptores(ln))}
    for f in feeders:
        for cp in (elms[f].GetObjs('ElmCoup') or []) if f in elms else []:
            if not int(getattr(cp, 'outserv', 0) or 0) and int(getattr(cp, 'on_off', 1) or 0):
                out.add(f'ElmCoup:{cp.loc_name}')
    return sorted(out)


def _abrir_maniobras(app, nombres, lineas: dict) -> tuple[list, list[str]]:
    """Abre las maniobras pedidas y devuelve lo que había para restituirlo, y las que no están."""
    antes, faltan, acopladores = [], [], None
    for m in nombres:
        clase, _, nombre = str(m).partition(':')
        objeto = None
        if clase == 'StaSwitch' and nombre in lineas:
            objeto = next((sw for sw in _interruptores(lineas[nombre]) if int(getattr(sw, 'on_off', 1) or 0)), None)
        elif clase == 'ElmCoup':
            if acopladores is None:
                acopladores = {c.loc_name: c for c in app.GetCalcRelevantObjects('*.ElmCoup') or []}
            objeto = acopladores.get(nombre)
        if objeto is None:
            faltan.append(str(m))
            continue
        antes.append((objeto, getattr(objeto, 'on_off', 1)))
        objeto.on_off = 0
    return antes, faltan


def _por_obra(escenarios: list[dict]) -> list[tuple[dict | None, list[dict]]]:
    """Los escenarios sin obra primero; después los de cada obra, en el orden en que llegan."""
    grupos: dict[str, tuple[dict | None, list[dict]]] = {'': (None, [])}
    for e in escenarios:
        obra = e.get('obra') or None
        clave = json.dumps(obra, sort_keys=True) if obra else ''
        grupos.setdefault(clave, (obra, []))[1].append(e)
    return [g for g in grupos.values() if g[1] or g[0] is None]


def ejecutar(app, plan: dict, cancelado=lambda: False) -> tuple[dict, int]:
    """Los escenarios en una copia del proyecto, y cada obra en la suya. Devuelve (informe, código)."""
    informe = {'project': plan['project'], 'case': plan.get('case'), 'escenarios': [], 'avisos': []}
    original = activar_proyecto(app, plan['project'], plan.get('folder'))
    if original is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    inicio, sello = time.monotonic(), int(time.time())
    grupos = [(None, [])] if plan.get('solo_tramos') else _por_obra(list(plan.get('escenarios') or []))
    for k, (obra, escenarios) in enumerate(grupos):
        if k and (cancelado() or time.monotonic() - inicio > float(plan.get('limite_s') or 600)):
            informe['avisos'].append('presupuesto de tiempo agotado o cancelado: se paró antes')
            break
        if k and not escenarios:
            continue
        nombre = f"{original.loc_name}_gemelo_{sello}" + (f'_o{k}' if k else '')
        rc = _en_una_copia(app, original, nombre, plan, informe, obra, escenarios, cancelado, inicio)
        original = activar_proyecto(app, plan['project'], plan.get('folder')) or original
        if rc:
            return informe, rc
    return informe, 0


def _en_una_copia(app, original, nombre_copia: str, plan: dict, informe: dict, obra: dict | None,
                  escenarios: list[dict], cancelado, inicio: float) -> int:
    """Una copia del proyecto con su obra, si la hay, y sus escenarios; la copia se borra al terminar."""
    feeders = list(plan.get('feeders') or [])
    # DIgSILENT no copia el proyecto activo: AddCopy devolvía None (IN191–TA295, 2026-10-22).
    original.Deactivate()
    copia = original.GetParent().AddCopy(original, nombre_copia)
    if copia is None:
        informe['error'] = 'DIgSILENT no copió el proyecto'
        return 2
    copia.Activate()
    try:
        identidad, caso = None, None
        nombre_caso = CASOS.get(plan.get('case') or '', plan.get('case'))
        if nombre_caso:
            caso = _caso(app, nombre_caso, plan.get('anio_casos'))
            if caso is None:
                informe['error'] = f'el proyecto no tiene el caso «{nombre_caso}»'
                return 2
            caso.Activate()
            identidad = caso_nativo(app, copia, caso, plan.get('case'))    # 045:RF-1
        raiz = clave_pf(copia)
        elms = {f.loc_name: f for f in copia.GetContents('*.ElmFeeder', 1)}
        lineas = {ln.loc_name: ln for f in feeders if f in elms for ln in elms[f].GetObjs('ElmLne')}
        if plan.get('solo_tramos'):
            informe['tramos'] = sorted(lineas)
            informe['maniobras'] = maniobras_de(app, elms, feeders, lineas)            # 082:RF-91
            informe['grafo'] = grafo(app, copia, raiz, feeders)
            return 0
        if obra is not None and not _construir_obra(app, copia, plan, obra, nombre_caso, informe):
            return 0
        if caso is not None:
            caso.Activate()
        _simular(app, plan, copia, raiz, feeders, lineas, identidad, escenarios, informe, cancelado, inicio)
        return 0
    finally:
        copia.Deactivate()
        copia.Delete()


def _construir_obra(app, copia, plan: dict, obra: dict, nombre_caso: str | None, informe: dict) -> bool:
    """082:RF-92: la obra de la escalera en la copia, evaluando (sin registro de aperturas ni dibujo), en el caso de los
    escenarios. Si no se puede construir, sus escenarios no se simulan y se dice por qué: sin la obra serían el estado
    intacto con otro nombre de familia."""
    pedido = {'project': copia.loc_name, 'folder': plan.get('folder'), 'feeders': list(plan.get('feeders') or []),
              'obras': [{**obra, 'casos': [nombre_caso or 'Sin proyecto']}], 'evaluando': True,
              **({'anio_casos': plan['anio_casos']} if plan.get('anio_casos') is not None else {})}
    hecho, _rc = _aplicador_de_obras()(app, pedido)
    fila = next(iter(hecho.get('obras') or []), {})
    if hecho.get('error') or fila.get('error') or not fila.get('variacion'):
        motivo = hecho.get('error') or fila.get('error') or 'no quedó su variación'
        informe['avisos'].append(f"la obra {obra.get('clase')} de {obra.get('alimentador')} no se construyó en la copia "
                                 f'({motivo}): sus escenarios no se simulan')
        return False
    return True


def _simular(app, plan: dict, copia, raiz: str, feeders: list[str], lineas: dict, identidad, escenarios: list[dict],
             informe: dict, cancelado, inicio: float) -> None:
    ldf = app.GetFromStudyCase('ComLdf')
    # 045:RF-12: la PINN solo aprende de flujos equilibrados; las redes con ramales monofásicos fuerzan el
    # desequilibrado (cargas_pf.flujo_de_carga) y sus episodios no enseñaban. La copia se borra al terminar.
    equilibrado = bool(plan.get('equilibrado'))
    if equilibrado:
        ldf.iopt_net = 0
    escala_original = getattr(ldf, 'scLoadFac', 100.0)
    limite = float(plan.get('limite_s') or 600)
    for e in escenarios:
        if cancelado() or time.monotonic() - inicio > limite:
            informe['avisos'].append('presupuesto de tiempo agotado o cancelado: se paró antes')
            break
        abiertos = [lineas[t] for t in e.get('tramos_abiertos') or [] if t in lineas]
        antes = [(ln, getattr(ln, 'outserv', 0)) for ln in abiertos]
        maniobras, faltan = [], []
        try:
            maniobras, faltan = _abrir_maniobras(app, e.get('maniobras_abiertas') or [], lineas)   # 082:RF-91
            if faltan:
                # Sin la maniobra el escenario sería el intacto con la familia de otro: no se simula.
                informe['avisos'].append(f"no está la maniobra {', '.join(faltan)}: su escenario no se simula")
                continue
            ldf.scLoadFac = float(escala_original) * float(e['factor_carga'])
            for ln in abiertos:
                ln.outserv = 1
            flujo = flujo_de_carga(app, monofasicos=False if equilibrado else None)
            fila = {'escenario': e, 'converge': flujo['converged']}
            if flujo['converged']:
                barras, tramos, frontera, info = _red(app, raiz)
                fila['lectura'] = {
                    'project': plan['project'], 'folder': plan.get('folder'), 'feeders': feeders,
                    'reopen_verified': True, 'caso_nativo': identidad, 'contexto': contexto_del_plan(plan),
                    'topologia': {'componentes': componentes(barras, tramos), 'frontera': frontera,
                                  'barras': info, 'grafo': grafo(app, copia, raiz, feeders,
                                                                 float(e['factor_carga']))},
                    'flujo': resultados(app, copia, raiz, feeders)}
            informe['escenarios'].append(fila)
        finally:
            for ln, v in antes:
                ln.outserv = v
            for sw, v in maniobras:
                sw.on_off = v
            ldf.scLoadFac = escala_original


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Escenarios del gemelo digital en una copia del proyecto '
                                            'de DIgSILENT, borrada al terminar (spec 024, T10)')
    p.add_argument('--plan', required=True)
    p.add_argument('--output-json', required=True)
    p.add_argument('--cancel-file', help='Si aparece, termina el escenario en curso y para')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    salida = Path(args.output_json)
    blocked = native_action_block_report(plan, 'gemelo_escenarios')
    if blocked:
        salida.write_text(json.dumps(blocked, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(blocked['error'])
        return 2
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('escenarios_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    cancel = Path(args.cancel_file) if args.cancel_file else None
    try:
        informe, codigo = ejecutar(app, plan, lambda: bool(cancel and cancel.exists()))
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito (008:RF-17)
        informe, codigo = {'project': plan.get('project'), 'error': repr(exc),
                           'traza': traceback.format_exc()}, 1
    salida.write_text(json.dumps(informe, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f"Escenarios de {plan.get('project')}: {len(informe.get('escenarios') or [])}, código {codigo}")
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

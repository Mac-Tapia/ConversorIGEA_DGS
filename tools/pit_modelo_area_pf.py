#!/usr/bin/env python
"""Sonda de DIgSILENT del modelo oficial del Área de Demanda: lo lee y le pone las cargas del F-100 (spec 114, RF-89 y
RF-90; tarea [DIgSILENT] T39).

Corre con el intérprete de PowerFactory y sobre una **copia** del proyecto importado del ``.pfd`` oficial (el arnés
la crea en la carpeta de pruebas y la borra al terminar): nunca sobre el del operador.

* ``--leer``: el inventario del modelo, para vincularlo con el F-100: las barras (``ElmTerm``) con su tensión y su
  subestación, las cargas concentradas (``ElmLod``) con su barra, P y Q, los transformadores de tres devanados y los
  casos de estudio (``IntCase``), que ``aplicacion/pit/modelo_area.casos_por_anio`` reparte por año y escenario.
* Sin esa opción, el plan de ``modelo_area.plan_de_cargas``: por cada año, activa su caso, pone en cada carga la P y la Q
  del F-100, corre ``ComLdf`` y lee tensiones y cargabilidades; al final restituye la P y la Q de cada carga (064: el
  estado queda como estaba, y el informe lo comprueba con ``estudios_red_pf.cambios_de_estado``).

    python tools/pit_modelo_area_pf.py --plan plan.json --output-json informe.json [--leer]

Códigos de salida: 0 hecho, 2 no se pudo o quedó algo cambiado, 3 sin API.
"""

from __future__ import annotations

import argparse
import json
import traceback
from pathlib import Path
from typing import Any


def _num(obj: Any, attr: str) -> float | None:
    try:
        v = obj.GetAttribute(attr)
    except Exception:  # noqa: BLE001  # justificado: la API de PowerFactory da errores propios por un atributo
        # que no existe en esta versión o sin resultados; queda sin valor, no se supone.
        return None
    return float(v) if isinstance(v, (int, float)) else None


def _barra_de(carga: Any) -> str | None:
    term = getattr(carga, 'bus1', None)
    term = term.cterm if term is not None and hasattr(term, 'cterm') else None
    return term.loc_name if term is not None else None


def _set_y_kv(carga: Any) -> dict[str, Any]:
    """La subestación (``cpSubstat`` de su barra) y la tensión nominal de la barra de una carga; sin ellas, nada."""
    term = getattr(carga, 'bus1', None)
    term = term.cterm if term is not None and hasattr(term, 'cterm') else None
    if term is None:
        return {}
    sub = getattr(getattr(term, 'cpSubstat', None), 'loc_name', None)
    out = {'kv': _num(term, 'uknom')}
    if sub:
        out['subestacion'] = sub
    return out


def leer(app: Any) -> dict[str, Any]:
    """El inventario del modelo: barras, cargas con su barra, transformadores de tres devanados y casos."""
    estudios = app.GetProjectFolder('study')
    return {
        'barras': [{'nombre': b.loc_name, 'kv': _num(b, 'uknom'),
                    'subestacion': getattr(getattr(b, 'cpSubstat', None), 'loc_name', None)}
                   for b in app.GetCalcRelevantObjects('*.ElmTerm')],
        # 107:RF-169: con la subestación y la tensión de su barra, cada carga es la «barra de carga» de su SET para
        # repartir el F-121 (``obras_pfd.cargas_por_anio``): las barras se llaman «1», «2»… y el nombre no basta.
        'cargas': [{'nombre': c.loc_name, 'barra': _barra_de(c), 'p_mw': _num(c, 'plini'), 'q_mvar': _num(c, 'qlini'),
                    **_set_y_kv(c)}
                   for c in app.GetCalcRelevantObjects('*.ElmLod')],
        'trafos3': [t.loc_name for t in app.GetCalcRelevantObjects('*.ElmTr3')],
        'casos': sorted(c.loc_name for c in (estudios.GetContents('*.IntCase', 1) if estudios else [])),
    }


def aplicar_plan(app: Any, plan: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Las cargas del F-100 en el caso de cada año, su flujo y la restitución de lo que había."""
    from convertersmartgrid.aplicacion.estudios_red_pf import cambios_de_estado
    from pit_pf import estado

    estudios = app.GetProjectFolder('study')
    casos = {c.loc_name: c for c in (estudios.GetContents('*.IntCase', 1) if estudios else [])}
    previo = app.GetActiveStudyCase()
    antes = estado(app)
    informe: dict[str, Any] = {'anios': {}, 'cambios': []}
    try:
        for anio, datos in sorted((plan.get('casos') or {}).items()):
            caso = casos.get(datos['caso'])
            if caso is None:
                informe['anios'][anio] = {'error': f'el proyecto no tiene el caso {datos["caso"]!r}'}
                continue
            caso.Activate()
            por_barra = {_barra_de(c): c for c in app.GetCalcRelevantObjects('*.ElmLod')}
            por_nombre = {c.loc_name: c for c in por_barra.values()}
            originales, sin_carga = [], []
            for x in datos.get('cargas') or []:
                c = por_nombre.get(x.get('carga')) or por_barra.get(x['barra'])
                if c is None:
                    sin_carga.append(x['barra'])
                    continue
                originales.append((c, c.plini, c.qlini))
                c.plini, c.qlini = float(x['p_mw']), float(x['q_mvar'])
            try:
                ret = app.GetFromStudyCase('ComLdf').Execute()
                informe['anios'][anio] = {
                    'caso': datos['caso'], 'return_code': ret, 'sin_carga': sin_carga,
                    'tensiones_pu': {b.loc_name: _num(b, 'm:u') for b in app.GetCalcRelevantObjects('*.ElmTerm')}
                    if ret == 0 else {},
                    'cargabilidad_pct': {o.loc_name: _num(o, 'c:loading') for p in ('*.ElmLne', '*.ElmTr2', '*.ElmTr3')
                                         for o in app.GetCalcRelevantObjects(p)} if ret == 0 else {}}
            finally:
                for c, p, q in originales:
                    c.plini, c.qlini = p, q
    finally:
        if previo is not None:
            previo.Activate()
        informe['cambios'] = cambios_de_estado(antes, estado(app))
    if informe['cambios']:
        informe['error'] = 'la sonda dejó cambiado: ' + ', '.join(informe['cambios'])
        return informe, 2
    return informe, 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Modelo oficial del Área de Demanda en DIgSILENT: inventario y cargas del '
                                            'F-100 por año (spec 114)')
    p.add_argument('--plan', required=True, help='JSON con project, folder y, para las cargas, el de plan_de_cargas')
    p.add_argument('--output-json', required=True, help='Informe de la sonda')
    p.add_argument('--leer', action='store_true', help='Solo el inventario del modelo')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('pit_modelo_area_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        from cargas_pf import activar_proyecto

        if activar_proyecto(app, plan['project'], plan.get('folder')) is None:
            informe, codigo = {'error': f'No se encontró el proyecto {plan["project"]!r}.'}, 2
        elif args.leer:
            informe, codigo = leer(app), 0
        else:
            informe, codigo = aplicar_plan(app, plan)
    except Exception as exc:  # noqa: BLE001 - el informe dice el error en vez de perderse
        traceback.print_exc()
        informe, codigo = {'error': f'Error inesperado: {exc}'}, 1
    Path(args.output_json).write_text(json.dumps(informe, indent=2, ensure_ascii=False, default=str) + '\n',
                                      encoding='utf-8')
    print(f'Informe: {args.output_json}')
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

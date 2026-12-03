#!/usr/bin/env python
"""Lleva los cambios del operador de un proyecto a otro de la misma red en DIgSILENT (028:RF-49).

Pisco (2026-12-02): el usuario puso a mano bancos en once alimentadores y 2 cables en paralelo en 26 tramos de la troncal
de PA217; después llegó un archivo de la red más nuevo (con PO101), y reconvertir crea un proyecto sin esos cambios.
Pidió copiarlos «en los mismos nodos». Los nodos y los tramos se llaman como su identificador en la base de la
distribuidora, así que el mismo nombre es el mismo sitio en el proyecto nuevo.

El plan lleva ``project``, ``folder`` y ``cambios`` (lo de :func:`convertersmartgrid.aplicacion.escaneo.cambios_del_operador`
sobre el escaneo del proyecto anterior). En «Sin proyecto» se crea una variación del operador (su nombre no es de los
del conversor, así que el escaneo la lee como suya y la calibración la respeta) y en ella:

* cada banco, con su nombre, en la misma barra, con sus kvar, sus escalones y su servicio;
* cada tramo, con su tipo, sus cables en paralelo, su largo y su servicio.

Un banco que ya está en su barra o un tramo que ya tiene esos valores no se toca: se puede repetir sin duplicar. Lo que
no está en el proyecto nuevo se dice y no detiene el resto.

    python tools/trasladar_operador_pf.py --plan plan.json --output-json informe.json

Códigos de salida: 0 hecho, 2 no se pudo (el informe dice por qué), 3 sin API.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _plural import cuenta  # noqa: E402
from cargas_pf import (activar_proyecto, adaptar_banco, crear_variacion, fases_de_barra, flujo_de_carga,  # noqa: E402
                       nombre_libre, nombre_pf)
from casos_pf import casos_del_proyecto  # noqa: E402

#: Nombre de la variación del operador en el proyecto nuevo: no empieza por ningún prefijo del conversor (028:RF-7).
VARIACION = 'Operador_traslado'


def _escalones(texto: Any) -> tuple[int, int]:
    """«1 de 2» del escaneo: (activos, máximo). Sin dato, un escalón."""
    m = re.match(r'\s*(\d+)\s*de\s*(\d+)', str(texto or ''))
    if not m:
        return 1, 1
    return max(int(m.group(1)), 0), max(int(m.group(2)), 1)


def _tipos_de_linea(app, proyecto) -> dict[str, Any]:
    """Los tipos de línea del proyecto y de su carpeta de equipos, por nombre."""
    tipos: dict[str, Any] = {}
    for carpeta in (proyecto, app.GetProjectFolder('equip')):
        for t in (carpeta.GetContents('*.TypLne', 1) if carpeta is not None else []) or []:
            tipos.setdefault(t.loc_name, t)
    return tipos


def _tramo(ln, t: dict, tipos: dict) -> tuple[str, str | None]:
    """Deja el tramo como lo dejó el operador. Devuelve (``aplicado`` o ``ya_estaba``, aviso)."""
    cambios: list[str] = []
    aviso = None
    if t.get('tipo'):
        actual = getattr(getattr(ln, 'typ_id', None), 'loc_name', None)
        if actual != t['tipo']:
            tipo = tipos.get(t['tipo'])
            if tipo is None:
                aviso = f"{t['tramo']}: el tipo {t['tipo']} no está en el proyecto; queda con {actual}"
            else:
                ln.typ_id = tipo
                cambios.append('tipo')
    if t.get('ternas') is not None and int(getattr(ln, 'nlnum', 1) or 1) != int(t['ternas']):
        ln.nlnum = int(t['ternas'])
        cambios.append('ternas')
    if t.get('km') is not None and abs(float(getattr(ln, 'dline', 0.0) or 0.0) - float(t['km'])) > 1e-6:
        ln.dline = float(t['km'])
        cambios.append('km')
    if t.get('en_servicio') is not None and (not int(getattr(ln, 'outserv', 0) or 0)) != bool(t['en_servicio']):
        ln.outserv = 0 if t['en_servicio'] else 1
        cambios.append('servicio')
    return ('aplicado' if cambios else 'ya_estaba'), aviso


def _banco(b: dict, barras: dict, bancos: dict) -> tuple[str, str | None]:
    """El banco del operador en su barra. Devuelve (``aplicado``, ``ya_estaba`` o ``sin_barra``, aviso)."""
    barra = barras.get(str(b.get('barra')))
    if barra is None:
        return 'sin_barra', f"{b.get('banco')}: la barra {b.get('barra')} no está en el proyecto"
    existente = bancos.get(str(b.get('banco')))
    if existente is not None:
        return 'ya_estaba', None
    activos, maximo = _escalones(b.get('escalones'))
    kvar = float(b.get('q_nominal_kvar') or 0.0)
    red = barra.GetParent()
    banco = red.CreateObject('ElmShnt', nombre_libre(red, 'ElmShnt', str(b['banco'])))
    cub = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{banco.loc_name}'))
    cub.obj_id, cub.obj_bus = banco, 0
    banco.shtype = 2                                    # condensador
    banco.ushnm = float(barra.uknom)
    banco.qcapn = kvar / 1000.0 / maximo                # el escaneo da los kvar del banco entero
    banco.ncapx, banco.ncapa = maximo, activos
    banco.i_cont, banco.iswitch = 0, 0
    banco.outserv = 0 if b.get('en_servicio', True) else 1
    adaptar_banco(banco, fases_de_barra(barra))
    return 'aplicado', None


def ejecutar(app, plan: dict) -> tuple[dict, int]:
    """Aplica los cambios del plan en «Sin proyecto». Devuelve (informe, código)."""
    informe: dict[str, Any] = {'project': plan.get('project'), 'variacion': None, 'avisos': [],
                               'tramos': {'aplicado': [], 'ya_estaba': [], 'no_encontrado': []},
                               'bancos': {'aplicado': [], 'ya_estaba': [], 'sin_barra': []}}
    cambios = plan.get('cambios') or {}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    casos = casos_del_proyecto(app)
    if casos.get('sin') is None:
        return {**informe, 'error': 'falta «Sin proyecto»: el traslado va en la calibración, no en el «Caso base»'}, 2
    inicial = app.GetActiveStudyCase()
    previa = None
    try:
        casos['sin'].Activate()
        previa = app.GetRecordingStage()
        variacion, _etapa = crear_variacion(app, VARIACION, 'traslado')
        informe['variacion'] = variacion.loc_name
        lineas = {ln.loc_name: ln for ln in app.GetCalcRelevantObjects('*.ElmLne') or []}
        tipos = _tipos_de_linea(app, proyecto)
        for t in cambios.get('tramos') or []:
            ln = lineas.get(str(t.get('tramo')))
            if ln is None:
                informe['tramos']['no_encontrado'].append(t.get('tramo'))
                continue
            estado, aviso = _tramo(ln, t, tipos)
            informe['tramos'][estado].append(t.get('tramo'))
            if aviso:
                informe['avisos'].append(aviso)
        barras = {b.loc_name: b for b in app.GetCalcRelevantObjects('*.ElmTerm') or []}
        bancos = {b.loc_name: b for b in app.GetCalcRelevantObjects('*.ElmShnt') or []}
        for b in cambios.get('bancos') or []:
            estado, aviso = _banco(b, barras, bancos)
            informe['bancos'][estado].append(b.get('banco'))
            if aviso:
                informe['avisos'].append(aviso)
        for x in cambios.get('sin_trasladar') or []:
            informe['avisos'].append(f"{x.get('alimentador')}: {x.get('que')} {x.get('nombre')} no se traslada solo: "
                                     'hágalo a mano en «Sin proyecto»')
        flujo = flujo_de_carga(app)
        informe['flujo'] = {'converge': bool(flujo.get('converge', flujo.get('ok'))), 'codigo': flujo.get('codigo')}
    finally:
        if previa is not None and app.GetRecordingStage() is not previa:
            try:
                previa.Activate(1)
            except Exception:  # noqa: BLE001 - la etapa del operador se devuelve si se puede; no tapa el resultado
                informe['avisos'].append('no se pudo devolver la grabación a la etapa que estaba grabando')
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    return informe, 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Lleva los cambios del operador (bancos y tramos) de un proyecto a otro de '
                                            'la misma red, en «Sin proyecto» (spec 028)')
    p.add_argument('--plan', required=True)
    p.add_argument('--output-json', required=True)
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    salida = Path(args.output_json)
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('trasladar_operador_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        informe, codigo = ejecutar(app, plan)
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito (008:RF-17)
        informe, codigo = {'project': plan.get('project'), 'error': repr(exc), 'traza': traceback.format_exc()}, 1
    salida.write_text(json.dumps(informe, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    t, b = informe.get('tramos') or {}, informe.get('bancos') or {}
    print(f"Traslado a {plan.get('project')}: {cuenta(len(t.get('aplicado') or []), 'tramo', 'tramos')} y "
          f"{cuenta(len(b.get('aplicado') or []), 'banco', 'bancos')} aplicados; "
          f"{len(t.get('ya_estaba') or []) + len(b.get('ya_estaba') or [])} ya estaban; "
          f"{len(t.get('no_encontrado') or []) + len(b.get('sin_barra') or [])} no están en el proyecto. "
          f"Código {codigo}", flush=True)
    for aviso in informe.get('avisos') or []:
        print(f'  aviso: {aviso}', flush=True)
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

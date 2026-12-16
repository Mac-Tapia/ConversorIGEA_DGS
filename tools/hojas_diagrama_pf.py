#!/usr/bin/env python
"""Hoja de cada diagrama frente a sus gráficos, en DIgSILENT (spec 022, RF-93).

DIgSILENT dimensiona la hoja de un diagrama importado con el recuadro de sus gráficos y la
orienta él (``cDrawOrient``: 1 apaisada, 0 vertical). No había ninguna herramienta que lo
comprobara en DIgSILENT (``prueba_representacion.py`` mira el DGS): esta dice, por cada
``IntGrfnet``, el recuadro de sus gráficos y conectores, su formato, su orientación y si todo
cae dentro. Solo lee, salvo con ``--corregir`` y ``--completar``.

``--corregir`` (RF-144): DIgSILENT guarda la hoja que crea a la medida con su nombre cortado a 40
caracteres y deja en el diagrama el nombre entero o «A0»: no la encuentra, muestra una A0 y la red
queda fuera de la hoja. En Chincha (2026-12-16) las SET 22, 23 y CHN se abrían en blanco con sus
1 074, 2 202 y 473 símbolos completos. Le da a la hoja un nombre que cabe y se lo pone al diagrama.

En Nasca por SET (2026-10-29) la SET 92, la 53 y la 56 son más altas que anchas y DIgSILENT
les dio hoja vertical; los vectores de los conectores llevan −1 en los puntos sin usar, que
no son del dibujo.

    python tools/hojas_diagrama_pf.py --proyecto 20261029-081235_CSG_SISTEMA_NASCA \
        --carpeta <carpeta del perfil de empresa> [--completar] [--corregir] [--output-json hojas.json]

Códigos de salida: 0 todas dentro, 1 alguna fuera o error inesperado, 2 proyecto que no
existe, 3 API de PowerFactory no disponible.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / 'src'), str(RAIZ / 'tools')]

#: ``cDrawOrient`` de DIgSILENT: 1 apaisada (horizontal), 0 vertical.
HORIZONTAL, VERTICAL = 1, 0
#: Lo que DIgSILENT pone en los puntos sin usar del vector de un conector.
SIN_PUNTO = -1.0
#: Lo que DIgSILENT admite en ``loc_name``: lo que pasa se corta sin avisar.
LARGO_NOMBRE = 40
#: Margen del dibujo en la hoja, en sus unidades, y holgura de la hoja: los que deja el DGS.
MARGEN, HOLGURA = 45.0, 1.05
#: Hojas normalizadas (mm), que DIgSILENT conoce por su nombre: los diagramas de subestación de LL202 usan «A5»,
#: que no está en la biblioteca ni en el proyecto (2026-12-16).
HOJAS_ISO = {'A0': (1188.0, 840.0), 'A1': (840.0, 594.0), 'A2': (594.0, 420.0), 'A3': (420.0, 297.0),
             'A4': (297.0, 210.0), 'A5': (210.0, 148.0)}


def _valor(obj, nombre: str):
    try:
        return obj.GetAttribute(nombre)
    except Exception:  # noqa: BLE001 - atributo ausente en otra versión o sin asignar
        return getattr(obj, nombre, None)


def _num(obj, nombre: str) -> float | None:
    valor = _valor(obj, nombre)
    return None if valor is None else float(valor)


def puntos_del_conector(rx, ry) -> list[tuple[float, float]]:
    """Los puntos del conector hasta el primero sin usar (−1, −1)."""
    out = []
    for x, y in zip(rx or [], ry or []):
        if float(x) == SIN_PUNTO and float(y) == SIN_PUNTO:
            break
        out.append((float(x), float(y)))
    return out


def recuadro(diagrama) -> tuple[float, float, float, float] | None:
    """``(xmin, ymin, xmax, ymax)`` de los gráficos y conectores del diagrama, o ``None``."""
    xs: list[float] = []
    ys: list[float] = []
    for g in diagrama.GetContents('*.IntGrf', 0) or []:
        x, y = _num(g, 'rCenterX'), _num(g, 'rCenterY')
        if x is not None and y is not None:
            xs.append(x)
            ys.append(y)
        for c in g.GetContents('*.IntGrfcon', 0) or []:
            for px, py in puntos_del_conector(_valor(c, 'rX'), _valor(c, 'rY')):
                xs.append(px)
                ys.append(py)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def hoja_efectiva(tam: tuple[float, float] | None, orientacion: int) -> tuple[float, float] | None:
    """La hoja con su orientación: vertical pone el lado mayor en el alto."""
    if tam is None:
        return None
    mayor, menor = max(tam), min(tam)
    return (menor, mayor) if orientacion == VERTICAL else (mayor, menor)


def orientacion_de(diagrama) -> int:
    """``cDrawOrient`` del diagrama; sin él, horizontal. El 0 es vertical, no «sin valor»."""
    valor = _num(diagrama, 'cDrawOrient')
    return HORIZONTAL if valor is None else int(valor)


def _cabe(caja, hoja) -> bool:
    return hoja is not None and caja[0] >= 0 and caja[1] >= 0 and caja[2] <= hoja[0] and caja[3] <= hoja[1]


def revisar(diagrama, formatos: dict[str, tuple[float, float]]) -> dict:
    """RF-93: la hoja del diagrama frente al recuadro de sus gráficos.

    El tamaño sale de la hoja que existe, no del «(ancho×alto)» del nombre: en Chincha (2026-12-16) el
    nombre decía 51350×26500, la hoja no existía con ese nombre y la comprobación daba «todo dentro».
    """
    caja = recuadro(diagrama)
    formato = str(_valor(diagrama, 'cDrawFormat') or '')
    orientacion = orientacion_de(diagrama)
    hoja = hoja_efectiva(formatos.get(formato), orientacion)
    # Sin gráficos no hay nada fuera: el «Geographic» vacío de Chincha (2026-10-29) salía FUERA
    # y daba código 1 a un proyecto con todas sus hojas bien.
    return {'diagrama': diagrama.loc_name, 'formato': formato, 'hoja_existe': formato in formatos,
            'orientacion': 'vertical' if orientacion == VERTICAL else 'horizontal',
            'hoja': list(hoja) if hoja else None, 'recuadro': list(caja) if caja else None,
            'dentro': caja is None or _cabe(caja, hoja)}


def _tamano(formato) -> tuple[float, float] | None:
    x, y = _num(formato, 'iSizeX'), _num(formato, 'iSizeY')
    return (x, y) if x and y else None


def _formatos(app, proyecto) -> dict[str, tuple[float, float]]:
    """Las hojas que existen: las de la biblioteca y las del proyecto, donde DIgSILENT deja las que crea."""
    out = dict(HOJAS_ISO)
    for origen in (app.GetGlobalLibrary(), proyecto):
        for f in (origen.GetContents('*.SetFormat', 1) if origen is not None else []) or []:
            tam = _tamano(f)
            if tam:
                out[f.loc_name] = tam
    return out


def nombre_que_cabe(diagrama: str, tam: tuple[float, float], usados: set[str]) -> str:
    """«<diagrama> (ancho×alto)» en 40 caracteres: se acorta el nombre del diagrama, nunca el tamaño."""
    n = 1
    while True:
        cola = f' ({tam[0]:.0f}x{tam[1]:.0f})' + (f' {n}' if n > 1 else '')
        nombre = diagrama[:LARGO_NOMBRE - len(cola)].rstrip() + cola
        if nombre not in usados:
            return nombre
        n += 1


def _hoja_propia(diagrama, caja, hojas: list):
    """La hoja que DIgSILENT creó para el diagrama y la orientación en que caben sus gráficos, o ``None``.

    Se reconoce por el principio del nombre, que es lo que queda tras el corte; se conserva la orientación
    del diagrama si con ella cabe todo.
    """
    principio = f'{diagrama.loc_name} ('[:LARGO_NOMBRE]
    actual = orientacion_de(diagrama)
    orden = (actual, VERTICAL if actual == HORIZONTAL else HORIZONTAL)
    caben = [(tam[0] * tam[1], i, orientacion) for i, f in enumerate(hojas)
             if f.loc_name.startswith(principio) and (tam := _tamano(f))
             for orientacion in orden if _cabe(caja, hoja_efectiva(tam, orientacion))]
    if not caben:
        return None
    menor = min(c[0] for c in caben)
    _area, i, orientacion = next(c for c in caben if c[0] == menor)
    return hojas[i], orientacion


def _recrear_hoja(proyecto, diagrama, caja, usados: set[str]):
    """La hoja que el diagrama nombra y no existe, creada con el tamaño que dice ese nombre, o ``None``.

    Pisco (2026-12-16): las dos hojas de Pampa de Ocas, «(20850x14440)», no estaban en el proyecto y no
    había ninguna que tomar. Solo con el tamaño declarado y si en él caben los gráficos: no se calcula otro.
    """
    m = re.search(r'\((\d+)x(\d+)\)$', str(_valor(diagrama, 'cDrawFormat') or ''))
    carpeta = next(iter(proyecto.GetContents('*.SetFoldpage', 1) or []), None)
    if m is None or carpeta is None:
        return None
    tam = (float(m.group(1)), float(m.group(2)))
    actual = orientacion_de(diagrama)
    for orientacion in (actual, VERTICAL if actual == HORIZONTAL else HORIZONTAL):
        if _cabe(caja, hoja_efectiva(tam, orientacion)):
            hoja = carpeta.CreateObject('SetFormat', nombre_que_cabe(diagrama.loc_name, tam, usados))
            if hoja is None:
                return None
            hoja.SetAttribute('iSizeX', int(tam[0]))
            hoja.SetAttribute('iSizeY', int(tam[1]))
            return hoja, orientacion
    return None


def _ampliar(proyecto, diagrama, caja, usados: set[str]):
    """022:RF-147: la hoja agrandada hasta el último gráfico, con el dibujo entero corrido si algo queda en negativo.

    SET 25 de Chincha (2026-12-16): la carga nueva de PE104, a 7,4 km, caía en (31041, −662) de una hoja de
    24920×17890 y no se veía. Se suma lo mismo a todos los símbolos y conectores: ni la escala ni las distancias
    cambian. Si DIgSILENT no deja mover uno, los ya movidos vuelven a su sitio.
    """
    formato = str(_valor(diagrama, 'cDrawFormat') or '')
    hoja = next((f for f in proyecto.GetContents('*.SetFormat', 1) or [] if f.loc_name == formato), None)
    if hoja is None or any(str(_valor(d, 'cDrawFormat') or '') == formato and d.GetFullName() != diagrama.GetFullName()
                           for d in proyecto.GetContents('*.IntGrfnet', 1) or []):
        return None
    dx, dy = (MARGEN - v if v < 0 else 0.0 for v in caja[:2])
    if dx or dy:
        antes: list[tuple] = []

        def poner(obj, attr, valor):
            antes.append((obj, attr, obj.GetAttribute(attr)))
            obj.SetAttribute(attr, valor)
        try:
            for g in diagrama.GetContents('*.IntGrf', 0) or []:
                if _num(g, 'rCenterX') is None or _num(g, 'rCenterY') is None:
                    continue
                poner(g, 'rCenterX', _num(g, 'rCenterX') + dx)
                poner(g, 'rCenterY', _num(g, 'rCenterY') + dy)
                for c in g.GetContents('*.IntGrfcon', 0) or []:
                    rx, ry = [float(v) for v in _valor(c, 'rX') or []], [float(v) for v in _valor(c, 'rY') or []]
                    n = len(puntos_del_conector(rx, ry))
                    poner(c, 'rX', [v + dx for v in rx[:n]] + rx[n:])
                    poner(c, 'rY', [v + dy for v in ry[:n]] + ry[n:])
        except Exception:
            for obj, attr, valor in reversed(antes):
                obj.SetAttribute(attr, valor)
            raise
    ancho, alto = ((v + d) * HOLGURA for v, d in zip(caja[2:], (dx, dy)))
    actual = _tamano(hoja)
    orientacion = orientacion_de(diagrama)
    efectiva = hoja_efectiva(actual, orientacion)
    # La hoja nunca se achica: solo crece el lado que no alcanza.
    ancho, alto = (max(v, e) for v, e in zip((ancho, alto), efectiva))
    tam = tuple(float(math.ceil(v / 10.0) * 10) for v in (max(ancho, alto), min(ancho, alto)))
    hoja.SetAttribute('iSizeX', int(tam[0]))
    hoja.SetAttribute('iSizeY', int(tam[1]))
    hoja.loc_name = nombre_que_cabe(diagrama.loc_name, tam, usados - {formato})
    return hoja, HORIZONTAL if ancho >= alto else VERTICAL


def corregir(app, proyecto) -> list[dict]:
    """RF-144: cada diagrama cuya hoja no existe, o deja fuera sus gráficos, toma la hoja hecha para él.

    Cambia la hoja y los dos campos de hoja del diagrama; los símbolos, solo corridos todos a la vez (RF-147).
    Se escribe sin caso de estudio activo, para que una variación que esté grabando no se quede el cambio.
    """
    formatos = _formatos(app, proyecto)
    pendientes = [d for d in proyecto.GetContents('*.IntGrfnet', 1) or [] if not revisar(d, formatos)['dentro']]
    if not pendientes:
        return []
    hojas = list(proyecto.GetContents('*.SetFormat', 1) or [])
    nombradas = {str(_valor(d, 'cDrawFormat') or '') for d in proyecto.GetContents('*.IntGrfnet', 1) or []}
    caso = app.GetActiveStudyCase()
    if caso is not None:
        caso.Deactivate()
    cambios = []
    try:
        if app.GetRecordingStage() is not None:
            raise RuntimeError('hay una etapa de expansión grabando: no se cambia ninguna hoja')
        for d in pendientes:
            propia = _hoja_propia(d, recuadro(d), hojas)
            if propia is None and str(_valor(d, 'cDrawFormat') or '') not in formatos:
                propia = _recrear_hoja(proyecto, d, recuadro(d), set(formatos))
                if propia is not None:
                    nombradas.add(propia[0].loc_name)
            if propia is None and str(_valor(d, 'cDrawFormat') or '') not in HOJAS_ISO:
                propia = _ampliar(proyecto, d, recuadro(d), set(formatos))
                if propia is not None:
                    nombradas.add(propia[0].loc_name)
            if propia is None:
                cambios.append({'diagrama': d.loc_name, 'corregido': False,
                                'motivo': 'el proyecto no tiene una hoja hecha para él donde quepan sus gráficos'})
                continue
            hoja, orientacion = propia
            antes = {'formato': str(_valor(d, 'cDrawFormat') or ''), 'orientacion': orientacion_de(d),
                     'hoja': hoja.loc_name}
            # Una hoja que otro diagrama ya encuentra por su nombre no se renombra: lo dejaría sin ella.
            if hoja.loc_name not in nombradas:
                hoja.loc_name = nombre_que_cabe(d.loc_name, _tamano(hoja), set(formatos) - {hoja.loc_name})
            d.SetAttribute('cDrawFormat', hoja.loc_name)
            d.SetAttribute('cDrawOrient', orientacion)
            formatos = _formatos(app, proyecto)
            nombradas.add(hoja.loc_name)
            leido = revisar(d, formatos)
            cambios.append({'diagrama': d.loc_name, 'corregido': leido['dentro'], 'antes': antes,
                            'formato': leido['formato'], 'orientacion': leido['orientacion'],
                            **({} if leido['dentro'] else {'motivo': 'DIgSILENT no guardó la hoja'})})
    finally:
        if caso is not None:
            caso.Activate()
    return cambios


def completar(app, proyecto) -> dict:
    """022:RF-146: dibuja lo que la red de «Con proyecto» tiene sin símbolo (016:RF-89) y repone el caso activo."""
    from cargas_pf import completar_diagrama
    from casos_pf import casos_del_proyecto

    con = casos_del_proyecto(app).get('con')
    if con is None:
        return {'error': 'el proyecto no tiene «Con proyecto»'}
    previo = app.GetActiveStudyCase()
    con.Activate()
    try:
        return completar_diagrama(app, proyecto)
    finally:
        if previo is not None:
            previo.Activate()


def ejecutar(app, plan: dict) -> tuple[dict, int]:
    """Revisa los diagramas del proyecto del plan y, con ``corregir``, les pone su hoja. Devuelve (informe, código)."""
    from cargas_pf import activar_proyecto

    informe: dict = {'project': plan.get('project'), 'diagramas': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    if plan.get('completar'):
        informe['dibujo'] = completar(app, proyecto)
    if plan.get('corregir'):
        informe['cambios'] = corregir(app, proyecto)
    formatos = _formatos(app, proyecto)
    informe['diagramas'] = [revisar(d, formatos)
                            for d in sorted(proyecto.GetContents('*.IntGrfnet', 1) or [],
                                            key=lambda d: d.loc_name)]
    informe['todas_dentro'] = all(d['dentro'] for d in informe['diagramas'])
    return informe, 0 if informe['todas_dentro'] else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Hoja de cada diagrama de un proyecto de DIgSILENT '
                                            'frente a sus gráficos; solo lee, salvo con --corregir y --completar (spec 022, RF-93 y RF-144 a RF-147)')
    p.add_argument('--proyecto', required=True, help='Nombre del proyecto en DIgSILENT')
    p.add_argument('--carpeta', help='Carpeta de proyectos del usuario (perfil de empresa)')
    p.add_argument('--corregir', action='store_true',
                   help='Pone a cada diagrama que se abre en blanco la hoja hecha para él')
    p.add_argument('--completar', action='store_true',
                   help='Dibuja lo que la red de «Con proyecto» tiene sin símbolo: nodos, líneas, SED y bancos')
    p.add_argument('--output-json', help='Informe en JSON')
    args = p.parse_args(argv)
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('hojas_diagrama_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        informe, codigo = ejecutar(app, {'project': args.proyecto, 'folder': args.carpeta, 'corregir': args.corregir,
                                         'completar': args.completar})
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito
        informe, codigo = {'project': args.proyecto, 'error': repr(exc),
                           'traza': traceback.format_exc()}, 1
    if args.output_json:
        Path(args.output_json).write_text(json.dumps(informe, indent=2, ensure_ascii=False) + '\n',
                                          encoding='utf-8')
    for clase, nombres in (informe.get('dibujo') or {}).items():
        print(f'  dibujado, {clase}: {nombres}', flush=True)
    for c in informe.get('cambios', []):
        print(f"  {c['diagrama']}: " + (f"hoja corregida, «{c['formato']}» {c['orientacion']}" if c['corregido']
                                        else f"SIN CORREGIR: {c['motivo']}"), flush=True)
    for d in informe.get('diagramas', []):
        caja = d['recuadro'] or [0, 0, 0, 0]
        print(f"  {d['diagrama']}: gráficos x {caja[0]:.0f}..{caja[2]:.0f}, y {caja[1]:.0f}..{caja[3]:.0f}; "
              f"hoja «{d['formato']}» {d['orientacion']} {d['hoja'] or 'NO EXISTE'}; "
              f"{'todo dentro' if d['dentro'] else 'FUERA'}", flush=True)
    if informe.get('error'):
        print(f"ERROR: {informe['error']}")
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

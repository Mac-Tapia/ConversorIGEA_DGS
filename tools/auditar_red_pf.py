#!/usr/bin/env python
"""Audita la red de un proyecto de DIgSILENT contra el DGS del archivo de la red, sin escribir nada (022:RF-128).

Lee por la API, con el «Caso base» activo (la red base, sin variaciones), cada barra con su coordenada y sus fases, cada
tramo con su tipo, su largo y sus cables en paralelo, cada SED con su tipo, cada fuente, seccionador, banco y regulador,
los cubículos con sus fases y lo que está dibujado en los unifilares; lo arma con la forma de un DGS leído y lo compara
con el DGS del archivo (``aplicacion.auditoria_red``). Con «Con proyecto», también las SED de las cargas nuevas
(variaciones ``Carga_``): su barra de media y de baja, el tipo del transformador y de la acometida según el catálogo, y su
dibujo, como las del sistema.

Usuario, 2026-12-11: las copias «(1)» de Nasca y Pisco se convirtieron del archivo del 03-08; el que vale es el de octubre.
Al terminar deja activo el caso que estaba.

    python tools/auditar_red_pf.py --proyecto "<proyecto>" --dgs SISTEMA_NASCA.dgs --output-json auditoria.json

Códigos de salida: 0 al día, 1 con diferencias, 2 sin el proyecto o sin «Caso base», 3 sin API de DIgSILENT.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

#: Clases de la red que se leen, con los atributos que cuentan (los mismos nombres que el DGS).
ATRIBUTOS: dict[str, tuple[str, ...]] = {
    'ElmTerm': ('uknom', 'GPSlat', 'GPSlon', 'phtech', 'outserv'),
    'ElmLne': ('dline', 'nlnum'),
    'ElmTr2': ('ntnum', 'outserv'),
    'ElmXnet': ('outserv',),
    'ElmCoup': ('on_off', 'nphase'),
    'ElmShnt': ('qcapn', 'ncapx', 'outserv'),
    'ElmVoltreg': ('outserv',),
    'ElmLod': ('plini', 'qlini', 'i_sym'),
}
CON_TIPO = {'ElmLne': 'TypLne', 'ElmTr2': 'TypTr2'}
#: Nombre de los tipos que crea el conversor desde las fichas del perfil (020:RF-21): ``TR_630kVA_…``.
TIPO_DE_FICHA = re.compile(r'^TR_\d+(?:\.\d+)?kVA_')
PREFIJO_CARGA = 'Carga_'


def _fid(obj) -> str:
    return str(obj.GetFullName())


def _valor(obj, atributo: str):
    try:
        v = getattr(obj, atributo)
    except AttributeError:
        return ''
    return '' if v is None else str(v)


def _de_la_red(obj) -> bool:
    """Dentro de una red (``ElmNet``) y no en una etapa de variación."""
    p = obj.GetParent()
    while p is not None:
        clase = p.GetClassName()
        if clase in ('IntSstage', 'IntScheme'):
            return False
        if clase == 'ElmNet':
            return True
        p = p.GetParent()
    return False


def inventario(app, prj) -> dict:
    """La red activa con la forma de ``validate.parse_dgs``: ``{clase: {'rows_dict': [...]}}``."""
    tablas: dict[str, list[dict]] = {c: [] for c in (*ATRIBUTOS, 'StaCubic', 'ElmFeeder', 'ElmNet', 'ElmSubstat',
                                                    *CON_TIPO.values())}
    carpetas: dict[str, object] = {}
    tipos: dict[str, object] = {}
    for clase, atributos in ATRIBUTOS.items():
        for o in app.GetCalcRelevantObjects(f'*.{clase}') or []:
            fila = {'FID': _fid(o), 'loc_name': o.loc_name, 'fold_id': _fid(o.GetParent())}
            fila.update({a: _valor(o, a) for a in atributos})
            carpetas[fila['fold_id']] = o.GetParent()
            if clase in CON_TIPO:
                t = getattr(o, 'typ_id', None)
                fila['typ_id'] = _fid(t) if t is not None else ''
                if t is not None:
                    tipos[fila['typ_id']] = t
            tablas[clase].append(fila)
            if clase == 'ElmTerm':
                for c in o.GetContents('*.StaCubic') or []:
                    elem = getattr(c, 'obj_id', None)
                    tablas['StaCubic'].append({
                        'FID': _fid(c), 'loc_name': c.loc_name, 'fold_id': fila['FID'],
                        'obj_id': _fid(elem) if elem is not None else '', 'obj_bus': _valor(c, 'obj_bus'),
                        **{k: _valor(c, k) for k in ('it2p1', 'it2p2', 'it2p3')}})
    for fid, carpeta in carpetas.items():
        clase = carpeta.GetClassName()
        if clase in ('ElmNet', 'ElmSubstat'):
            tablas[clase].append({'FID': fid, 'loc_name': carpeta.loc_name, 'fold_id': _fid(carpeta.GetParent())})
    for fid, t in tipos.items():
        tablas[t.GetClassName()].append({'FID': fid, 'loc_name': t.loc_name})
    for f in prj.GetContents('*.ElmFeeder', 1) or []:
        if _de_la_red(f):
            cub = getattr(f, 'obj_id', None)
            tablas['ElmFeeder'].append({'FID': _fid(f), 'loc_name': f.loc_name, 'fold_id': _fid(f.GetParent()),
                                        'obj_id': _fid(cub) if cub is not None else ''})
    return {c: {'rows_dict': filas} for c, filas in tablas.items()}


def dibujados(prj) -> set[str]:
    """Los elementos con un objeto gráfico en algún unifilar del proyecto."""
    out: set[str] = set()
    for grafico in prj.GetContents('*.IntGrfnet', 1) or []:
        for g in grafico.GetContents('*.IntGrf', 1) or []:
            obj = getattr(g, 'pDataObj', None)
            if obj is not None:
                out.add(_fid(obj))
    return out


def sed_nuevas(app, base_inv: dict, vistos: set[str]) -> list[dict]:
    """Las SED que el caso activo tiene y la red base no: las de las cargas nuevas, con lo que las hace como las del
    sistema."""
    en_base = {r['loc_name'] for r in base_inv['ElmTr2']['rows_dict']}
    out = []
    for tr in app.GetCalcRelevantObjects('*.ElmTr2') or []:
        if tr.loc_name in en_base:
            continue
        lados: dict[str, list] = {'mt': [], 'bt': []}
        for puerto, lado in (('bushv', 'mt'), ('buslv', 'bt')):
            cub = getattr(tr, puerto, None)
            barra = getattr(cub, 'cterm', None) if cub is not None else None
            if barra is not None:
                lados[lado].append(barra)
        tipos_lne = sorted({getattr(getattr(c, 'obj_id', None), 'typ_id', None).loc_name
                            for b in lados['mt'] for c in b.GetContents('*.StaCubic') or []
                            if getattr(c, 'obj_id', None) is not None and c.obj_id.GetClassName() == 'ElmLne'
                            and getattr(c.obj_id, 'typ_id', None) is not None})
        sed = tr.GetParent()
        carga = next((c.obj_id.loc_name for b in lados['bt'] for c in b.GetContents('*.StaCubic') or []
                      if getattr(c, 'obj_id', None) is not None and c.obj_id.GetClassName() == 'ElmLod'), None)
        t = getattr(tr, 'typ_id', None)
        out.append({'sed': sed.loc_name if sed.GetClassName() == 'ElmSubstat' else tr.loc_name, 'carga': carga,
                    'transformador': tr.loc_name, 'tipo_tr': t.loc_name if t is not None else None,
                    'tipos_lne': tipos_lne, 'barras_mt': [b.loc_name for b in lados['mt']],
                    'barras_bt': [b.loc_name for b in lados['bt']], 'dibujada': _fid(tr) in vistos})
    return out


def auditar_proyecto(app, proyecto: str, archivo: dict, *, con_nuevas: bool = True) -> tuple[dict, int]:
    from casos_pf import caso
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto, nombre_de_perfil
    from convertersmartgrid.aplicacion import auditoria_red as ar

    prj = activar_proyecto(app, proyecto, nombre_de_perfil())
    if prj is None:
        return {'error': f'no está el proyecto {proyecto}'}, 2
    antes = app.GetActiveStudyCase()
    base = caso(app, 'base')
    if base is None:
        return {'error': f'{proyecto} no tiene «Caso base»'}, 2
    try:
        base.Activate()
        inv = inventario(app, prj)
        vistos = dibujados(prj)
        informe = {'proyecto': proyecto, **ar.auditar(inv, archivo, dibujados=vistos)}
        if con_nuevas:
            con = caso(app, 'con')
            if con is not None:
                con.Activate()
                tipos_tr = {r['loc_name'] for r in (archivo.get('TypTr2') or {}).get('rows_dict') or []}
                tipos_tr |= {r['loc_name'] for r in inv['TypTr2']['rows_dict'] if TIPO_DE_FICHA.match(r['loc_name'])}
                nuevas = sed_nuevas(app, inv, vistos)
                tipos_tr |= {s['tipo_tr'] for s in nuevas if s['tipo_tr'] and TIPO_DE_FICHA.match(s['tipo_tr'])}
                tipos_lne = {r['loc_name'] for r in (archivo.get('TypLne') or {}).get('rows_dict') or []}
                informe['cargas_nuevas'] = ar.auditar_nuevas(nuevas, tipos_tr=tipos_tr, tipos_lne=tipos_lne)
    finally:
        if antes is not None:
            antes.Activate()
    informe['frase'] = ar.frase(informe)
    malas = [s for s in informe.get('cargas_nuevas') or [] if not s['como_el_sistema']]
    return informe, 0 if informe['al_dia'] and not malas and not informe['sin_dibujo'] else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    p.add_argument('--proyecto', required=True)
    p.add_argument('--dgs', type=Path, required=True, help='El DGS del archivo de la red con el que se compara')
    p.add_argument('--output-json', type=Path, required=True)
    p.add_argument('--sin-cargas-nuevas', action='store_true', help='Solo la red base, sin «Con proyecto»')
    args = p.parse_args(argv)
    try:                                           # la consola de Windows (cp1252) no escribe «→»
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    except (AttributeError, ValueError):
        pass
    from convertersmartgrid.adaptadores import pf_arnes
    from convertersmartgrid.adaptadores.validate import parse_dgs

    archivo = parse_dgs(args.dgs)
    try:
        app = pf_arnes.conectar('auditar_red_pf')
    except pf_arnes.PFNoDisponible as exc:
        print(f'error: {exc}', flush=True)
        return 3
    informe, rc = auditar_proyecto(app, args.proyecto, archivo, con_nuevas=not args.sin_cargas_nuevas)
    informe['dgs'] = str(args.dgs)
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=1, default=list), encoding='utf-8')
    print(f"error: {informe['error']}" if informe.get('error') else informe['frase'], flush=True)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())

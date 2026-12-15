#!/usr/bin/env python
"""Devuelve lo físico de un caso de DIgSILENT a como lo leyó el gemelo antes de una corrida (101:RF-25).

Pisco(1) (2026-12-11): una primera versión de la recalibración solo en demandas (101:RF-23) retiró lo que llevaba las
marcas del conversor: devolvió 100 transformadores de la variación ``SED_NTP_`` al «Caso base» y borró los 26 bancos
``BC_CAL_``. En esa copia eran el trabajo del operador, y la red dejó de converger aun con las cargas casi a cero. Borrar
en DIgSILENT no se deshace (sin versiones ni papelera), pero la lectura del gemelo de antes de la corrida
(``gemelo_lectura_*.json``, 024) guarda de cada transformador los datos de su tipo y sus unidades, y de cada banco su
barra, sus escalones y su potencia.

Con esa lectura, en el caso que se leyó («Sin proyecto»):

- cada transformador cuyo tipo o unidades no son los leídos toma un tipo del proyecto con los mismos datos (kVA, tensión
  de cortocircuito, pérdidas, magnetización y tensiones) y sus unidades, escrito en la etapa de ``SED_NTP_`` como hace la
  calibración (101:RF-18); sin un tipo igual en el proyecto no se toca y se dice;
- cada banco leído que ya no está se crea otra vez en su barra con su nombre, sus escalones y su potencia, en la red con
  las variaciones apartadas como :func:`ajuste_cabecera_pf.poner_bancos`, fuera de servicio en el «Caso base» y en
  servicio, como se leyó, en los demás casos.

Después corre el flujo de carga y relee los kVA. Con ``--simular`` solo dice lo que haría.

    python tools/restituir_fisico_pf.py --proyecto P --lectura gemelo_lectura_X.json --output-json informe.json

Códigos de salida: 0 bien, 1 restituido pero el flujo no converge o algo quedó sin restituir, 2 error de datos, 3 sin la
API de DIgSILENT.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

#: Los datos del tipo que se comparan; los de la lectura vienen de float32 de DIgSILENT.
DATOS_DEL_TIPO = ('strn', 'uktr', 'pcutr', 'pfe', 'curmg')
TOLERANCIA = 1e-4


def clave_de_red(nombre: str) -> str:
    """La ruta de un objeto desde «Network Model», igual en la lectura del gemelo y en ``GetFullName``."""
    texto = str(nombre).split(':', 1)[-1] if str(nombre).startswith('Elm') else str(nombre)
    marca = 'Network Model.IntPrjfolder'
    return texto.split(marca, 1)[-1] if marca in texto else texto


def _igual(a, b) -> bool:
    try:
        return math.isclose(float(a), float(b), rel_tol=TOLERANCIA, abs_tol=1e-9)
    except (TypeError, ValueError):
        return False


def tipo_igual(leido: dict, datos: dict, kv_alta: float | None = None, kv_baja: float | None = None) -> bool:
    """Si un tipo (``datos``: sus ``strn``, ``uktr``…, y ``utrn_h``/``utrn_l``) es el leído por el gemelo."""
    if not all(_igual(leido.get(k), datos.get(k)) for k in DATOS_DEL_TIPO if leido.get(k) is not None):
        return False
    for kv, campo in ((kv_alta, 'utrn_h'), (kv_baja, 'utrn_l')):
        if kv and datos.get(campo) and not math.isclose(float(kv), float(datos[campo]), rel_tol=0.02):
            return False
    return True


def transformadores_leidos(lectura: dict) -> dict[str, dict]:
    """De la lectura del gemelo, por ruta de red: los datos del tipo, las unidades y las tensiones de cada transformador."""
    out = {}
    for rama in ((lectura.get('topologia') or {}).get('grafo') or {}).get('ramas') or []:
        if rama.get('clase') != 'ElmTr2':
            continue
        out[clave_de_red(rama['id'])] = {'tipo': rama.get('tipo') or {}, 'unidades': int(rama.get('unidades') or 1),
                                         'kv_alta': rama.get('u_desde_kv'), 'kv_baja': rama.get('u_hasta_kv')}
    return out


def cambios_de_transformadores(leidos: dict[str, dict], actuales: dict[str, dict]) -> list[str]:
    """Las rutas cuyo tipo o unidades actuales (``{'tipo': datos, 'unidades': n}``) no son los leídos."""
    cambios = []
    for clave, leido in leidos.items():
        actual = actuales.get(clave)
        if actual is None:
            continue
        if actual['unidades'] != leido['unidades'] or not tipo_igual(leido['tipo'], actual['tipo']):
            cambios.append(clave)
    return sorted(cambios)


def bancos_leidos(lectura: dict) -> dict[str, dict]:
    """De la lectura, por nombre: la barra, la potencia por escalón, los escalones, la tensión y si estaba en servicio."""
    out = {}
    for b in ((lectura.get('topologia') or {}).get('grafo') or {}).get('bancos') or []:
        nombre = clave_de_red(b['id']).rsplit('\\', 1)[-1].rsplit('.', 1)[0]
        out[nombre] = {'barra': clave_de_red(b.get('nodo') or ''), 'q_paso_mvar': float(b.get('q_paso_mvar') or 0.0),
                       'escalones': max(1, int(round(float(b.get('escalones') or 1)))),
                       'ushnm': float(b.get('ushnm') or 0.0), 'en_servicio': bool(b.get('en_servicio'))}
    return out


def bancos_que_faltan(leidos: dict[str, dict], actuales: set[str]) -> list[str]:
    return sorted(n for n in leidos if n not in actuales)


def _datos_de_tipo(tipo) -> dict:
    return {k: getattr(tipo, k, None) for k in (*DATOS_DEL_TIPO, 'utrn_h', 'utrn_l')}


def restituir(app, proyecto: str, lectura: dict, *, simular: bool = False) -> tuple[dict, int]:
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto, nombre_de_perfil
    import ajuste_cabecera_pf as acp
    from cargas_pf import adaptar_banco, fases_de_barra, nombre_pf
    from casos_pf import caso as caso_del_sistema

    prj = activar_proyecto(app, proyecto, nombre_de_perfil())
    if prj is None:
        return {'error': f'no está el proyecto {proyecto}'}, 2
    if lectura.get('project') and lectura['project'] != proyecto:
        return {'error': f"la lectura es de {lectura['project']}, no de {proyecto}"}, 2
    base, sin, con = (caso_del_sistema(app, 'base'), caso_del_sistema(app, 'sin', None),
                      caso_del_sistema(app, 'con', None))
    if sin is None:
        return {'error': f'{proyecto} no tiene «Sin proyecto»'}, 2
    sin.Activate()
    informe: dict = {'proyecto': proyecto, 'caso': sin.loc_name, 'fecha': time.strftime('%Y-%m-%dT%H:%M:%S'),
                     'simulado': simular, 'avisos': []}
    leidos = transformadores_leidos(lectura)
    trs = {clave_de_red(tr.GetFullName()): tr for tr in app.GetCalcRelevantObjects('*.ElmTr2') or []}
    actuales = {k: {'tipo': _datos_de_tipo(tr.typ_id) if tr.typ_id else {},
                    'unidades': max(1, int(getattr(tr, 'ntnum', 1) or 1))} for k, tr in trs.items()}
    cambios = cambios_de_transformadores(leidos, actuales)
    tipos = [t for t in prj.GetContents('*.TypTr2', 1) or []]
    elegidos, sin_tipo = {}, []
    for clave in cambios:
        leido = leidos[clave]
        tipo = next((t for t in tipos if tipo_igual(leido['tipo'], _datos_de_tipo(t), leido['kv_alta'],
                                                    leido['kv_baja'])), None)
        if tipo is None:
            sin_tipo.append(clave.rsplit('\\', 1)[-1])
        else:
            elegidos[clave] = tipo
    informe['transformadores'] = {'distintos': len(cambios), 'restituidos': sorted(c.rsplit('\\', 1)[-1]
                                                                                   for c in elegidos),
                                  'sin_tipo_igual': sin_tipo}
    bancos = bancos_leidos(lectura)
    presentes = {o.loc_name for o in prj.GetContents('*.ElmShnt', 1) or []}
    faltan = bancos_que_faltan(bancos, presentes)
    informe['bancos'] = {'faltan': faltan, 'creados': []}
    if simular:
        return informe, 0
    if elegidos:
        ajena = acp._etapa_ajena(app)
        avisos: list[str] = []
        variacion = acp.nombre_de_la_propia(app, acp.PREFIJO_SED_NTP, proyecto, avisos)
        informe['avisos'] += avisos
        acp.variacion_grabando(app, variacion, 'sed_ntp')
        for clave, tipo in elegidos.items():
            trs[clave].typ_id, trs[clave].ntnum = tipo, leidos[clave]['unidades']
        aviso = acp._devolver_grabacion(app, ajena)
        if aviso:
            informe['avisos'].append(aviso)
    if faltan:
        barras = {clave_de_red(b.GetFullName()): b for b in prj.GetContents('*.ElmTerm', 1) or []}
        activas = list(app.GetActiveNetworkVariations() or [])
        for v in activas:
            v.Deactivate()
        try:
            if app.GetRecordingStage() is not None:
                informe['avisos'].append('una etapa sigue grabando con las variaciones apartadas: los bancos no se '
                                         'crean, porque irían a ella y no a la red')
                # 101:RF-29 (11-12): antes se vaciaba ``faltan`` y el informe salía «completo» con rc 0 sin haber
                # creado ningún banco; ahora la lista se conserva y el rc dice que faltan.
                por_crear: list[str] = []
            else:
                por_crear = list(faltan)
            for nombre in por_crear:
                b = bancos[nombre]
                barra = barras.get(b['barra'])
                if barra is None:
                    informe['avisos'].append(f"{nombre}: no está su barra {b['barra']}; no se crea")
                    continue
                red = barra.GetParent()
                while red is not None and red.GetClassName() != 'ElmNet':
                    red = red.GetParent()
                banco = red.CreateObject('ElmShnt', nombre)
                cub = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{nombre}'))
                cub.obj_id, cub.obj_bus = banco, 0
                banco.shtype = 2
                banco.ushnm = b['ushnm'] or float(barra.uknom)
                banco.qcapn = b['q_paso_mvar']
                banco.ncapx = banco.ncapa = b['escalones']
                banco.i_cont, banco.iswitch = 0, 0
                adaptar_banco(banco, fases_de_barra(barra))
                informe['bancos']['creados'].append(nombre)
        finally:
            for v in activas:
                v.Activate()
        creados = set(informe['bancos']['creados'])
        for caso in (base, sin, con):
            if caso is None:
                continue
            caso.Activate()
            for o in app.GetCalcRelevantObjects('*.ElmShnt') or []:
                if o.loc_name in creados:
                    o.outserv = 1 if caso is base else (0 if bancos[o.loc_name]['en_servicio'] else 1)
            escenario = app.GetActiveScenario()
            if escenario is not None:
                escenario.Save()
        sin.Activate()
    ldf = app.GetFromStudyCase('ComLdf')
    rc = ldf.Execute() if ldf is not None else None
    informe['converge'] = rc == 0
    trs = {clave_de_red(tr.GetFullName()): tr for tr in app.GetCalcRelevantObjects('*.ElmTr2') or []}
    actuales = {k: {'tipo': _datos_de_tipo(tr.typ_id) if tr.typ_id else {},
                    'unidades': max(1, int(getattr(tr, 'ntnum', 1) or 1))} for k, tr in trs.items()}
    informe['transformadores']['distintos_despues'] = len(cambios_de_transformadores(leidos, actuales))
    completo = not sin_tipo and len(informe['bancos']['creados']) == len(faltan)
    return informe, 0 if informe['converge'] and completo else 1


# --------------------------------------------------------------------------- 101:RF-29: desde el proyecto de origen
#: La variación del conversor donde se repone lo que la copia no trae: se apaga o se borra sin tocar lo del operador.
PREFIJO_REPOSICION = 'Reposicion_'
#: Lo físico que una copia puede no traer y que impide converger: reguladores y bancos (LL203 de NA(1), 11-12: la copia
#: no traía el regulador del original y la MT caía a 0,69 pu).
CLASES_REPONIBLES = ('ElmVoltreg', 'ElmShnt')
#: Los puertos de un elemento hacia sus barras: el regulador usa ``bush``/``busl`` (no tiene ``bus2``), el banco ``bus1``.
PUERTOS = ('bus1', 'bus2', 'bush', 'busl', 'bushv', 'buslv')


def proyecto_de_origen(nombre: str) -> str | None:
    """El proyecto del que DIgSILENT hizo la copia: «P(1)» → «P»; ``None`` si el nombre no es de una copia."""
    import re

    m = re.match(r'^(.*\S)\s*\(\d+\)$', str(nombre or '').strip())
    return m.group(1) if m else None


def ruta_relativa(obj, prj) -> str:
    """La ruta de ``obj`` dentro de su proyecto: la misma en el original y en su copia."""
    completo, base = str(obj.GetFullName()), str(prj.GetFullName())
    return completo[len(base):].lstrip('\\') if completo.startswith(base) else clave_de_red(completo)


def _puertos(elemento) -> dict:
    out = {}
    for a in PUERTOS:
        try:
            cub = getattr(elemento, a, None)
        except AttributeError:
            cub = None
        if cub is not None and getattr(cub, 'cterm', None) is not None:
            out[a] = cub
    return out


def inventario_fisico(prj) -> dict:
    """De un proyecto, sin activarlo: cada regulador y banco por su ruta, con las barras de sus puertos y su servicio, y
    el nombre de cada variación."""
    inv: dict = {c: {} for c in CLASES_REPONIBLES}
    for clase in CLASES_REPONIBLES:
        for o in prj.GetContents(f'*.{clase}', 1) or []:
            tipo = getattr(o, 'typ_id', None)
            inv[clase][ruta_relativa(o, prj)] = {
                'nombre': o.loc_name, 'outserv': int(getattr(o, 'outserv', 0) or 0),
                'puertos': {a: ruta_relativa(c.cterm, prj) for a, c in _puertos(o).items()},
                'tipo': getattr(tipo, 'loc_name', None)}
    inv['variaciones'] = sorted({v.loc_name for v in prj.GetContents('*.IntScheme', 1) or []})
    return inv


def faltan_del_origen(origen: dict, copia: dict) -> dict:
    """101:RF-29: lo que el original trae y la copia no: reguladores y bancos por su ruta, y variaciones por su nombre
    (las del conversor no cuentan: las rehace él)."""
    out = {c: sorted(set(origen.get(c) or {}) - set(copia.get(c) or {})) for c in CLASES_REPONIBLES}
    propias = ('Fichas_', 'SED_NTP_', 'Central_', 'Carga_', PREFIJO_REPOSICION)
    out['variaciones'] = sorted(v for v in set(origen.get('variaciones') or []) - set(copia.get('variaciones') or [])
                                if not v.startswith(propias))
    return out


def _por_ruta(prj, clase: str) -> dict:
    return {ruta_relativa(o, prj): o for o in prj.GetContents(f'*.{clase}', 1) or []}


def _flujo(app) -> dict:
    ldf = app.GetFromStudyCase('ComLdf')
    rc = ldf.Execute() if ldf is not None else None
    return {'converge': rc == 0, 'codigo': rc}


def reponer_desde_origen(app, proyecto: str, origen: str, *, simular: bool = False) -> tuple[dict, int]:
    """101:RF-29: en la copia ``proyecto``, repone del proyecto ``origen`` los reguladores y bancos que no trae, en la
    variación ``Reposicion_<proyecto>``, conectados a las mismas barras; las variaciones del operador que faltan se dicen
    (no se copian: sus etapas apuntan a la red del original). Antes y después corre el flujo de «Sin proyecto» y relee
    la copia: lo que no aparece al releer no cuenta como repuesto."""
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto, buscar_proyecto, nombre_de_perfil
    import ajuste_cabecera_pf as acp
    from cargas_pf import nombre_pf
    from casos_pf import caso as caso_del_sistema

    carpeta = nombre_de_perfil()
    prj_origen = buscar_proyecto(app, origen, carpeta)
    if prj_origen is None:
        return {'error': f'no está el proyecto de origen {origen}'}, 2
    inv_origen = inventario_fisico(prj_origen)
    prj = activar_proyecto(app, proyecto, carpeta)
    if prj is None:
        return {'error': f'no está el proyecto {proyecto}'}, 2
    sin, con = caso_del_sistema(app, 'sin', None), caso_del_sistema(app, 'con', None)
    if sin is None:
        return {'error': f'{proyecto} no tiene «Sin proyecto»'}, 2
    sin.Activate()
    faltan = faltan_del_origen(inv_origen, inventario_fisico(prj))
    informe: dict = {'proyecto': proyecto, 'origen': origen, 'fecha': time.strftime('%Y-%m-%dT%H:%M:%S'),
                     'simulado': simular, 'faltan': faltan, 'repuestos': [], 'no_repuestos': [], 'avisos': [],
                     'antes': _flujo(app)}
    if faltan['variaciones']:
        informe['avisos'].append('Variaciones del original que la copia no trae (no se copian: sus etapas son de la '
                                 'red del original; actívelas o cópielas en DIgSILENT): '
                                 + ', '.join(faltan['variaciones']) + '.')
    if simular or not any(faltan[c] for c in CLASES_REPONIBLES):
        informe['despues'] = informe['antes']
        return informe, 0 if informe['antes']['converge'] else 1
    barras = _por_ruta(prj, 'ElmTerm')
    redes = _por_ruta(prj, 'ElmNet')
    originales = {c: _por_ruta(prj_origen, c) for c in CLASES_REPONIBLES}
    ajena = acp._etapa_ajena(app)
    avisos: list[str] = []
    nombre = acp.nombre_de_la_propia(app, PREFIJO_REPOSICION, proyecto, avisos)
    informe['avisos'] += avisos
    variacion, _creada = acp.variacion_grabando(app, nombre, 'reposicion')
    informe['variacion'] = variacion.loc_name
    try:
        for clase in CLASES_REPONIBLES:
            for ruta in faltan[clase]:
                datos, original = inv_origen[clase][ruta], originales[clase][ruta]
                ausentes = sorted(b for b in datos['puertos'].values() if b not in barras)
                red = redes.get(ruta_relativa(original.GetParent(), prj_origen))
                if ausentes or red is None:
                    informe['no_repuestos'].append({'clase': clase, 'nombre': datos['nombre'], 'motivo': (
                        f"la copia no tiene {', '.join(ausentes)}" if ausentes else 'la copia no tiene su red')})
                    continue
                error, nuevo = red.PasteCopy(original, 1)
                if error or nuevo is None:
                    informe['no_repuestos'].append({'clase': clase, 'nombre': datos['nombre'],
                                                    'motivo': f'DIgSILENT no lo copió (código {error})'})
                    continue
                for lado, (puerto, barra) in enumerate(sorted(datos['puertos'].items())):
                    cub = barras[barra].CreateObject('StaCubic', nombre_pf(f'Cub_{datos["nombre"]}_{puerto}'))
                    cub.obj_id, cub.obj_bus = nuevo, lado
                    try:
                        # DIgSILENT conecta por ``obj_id``/``obj_bus`` del cubículo; donde el puerto es de solo
                        # lectura, la relectura de abajo dice si quedó conectado.
                        setattr(nuevo, puerto, cub)
                    except (AttributeError, TypeError):
                        pass
                nuevo.outserv = datos['outserv']
                informe['repuestos'].append({'clase': clase, 'nombre': datos['nombre'], 'barras': datos['puertos']})
    finally:
        aviso = acp._devolver_grabacion(app, ajena)
        if aviso:
            informe['avisos'].append(aviso)
    # La variación también en «Con proyecto», que se rehace desde «Sin proyecto» (025:RF-61) y debe verla igual.
    if con is not None:
        con.Activate()
        if not any(acp._misma_pf(v, variacion) for v in (app.GetActiveNetworkVariations() or [])):
            variacion.Activate()
        sin.Activate()
    # Releer (lección del 27-11: un cambio de DIgSILENT se da por hecho solo si se relee).
    ahora = inventario_fisico(prj)
    for r in list(informe['repuestos']):
        clase = r['clase']
        if not any(d['nombre'] == r['nombre'] and d['puertos'] == r['barras'] for d in ahora[clase].values()):
            informe['repuestos'].remove(r)
            informe['no_repuestos'].append({**r, 'motivo': 'no aparece al releer la copia'})
    informe['despues'] = _flujo(app)
    completo = not informe['no_repuestos']
    return informe, 0 if informe['despues']['converge'] and completo else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    p.add_argument('--proyecto', required=True)
    fuente = p.add_mutually_exclusive_group(required=True)
    fuente.add_argument('--lectura', type=Path, help='gemelo_lectura_*.json de antes de la corrida (101:RF-25)')
    fuente.add_argument('--origen', nargs='?', const='', default=None,
                        help='El proyecto original de la copia (101:RF-29); sin valor, el nombre sin «(n)»')
    p.add_argument('--output-json', type=Path, required=True)
    p.add_argument('--simular', action='store_true', help='Solo dice lo que haría')
    args = p.parse_args(argv)
    if args.origen is not None:
        origen = args.origen or proyecto_de_origen(args.proyecto)
        if not origen:
            print(f'error: {args.proyecto} no es una copia «(n)»: diga su proyecto de origen con --origen.', flush=True)
            return 2
        from convertersmartgrid.adaptadores import pf_arnes
        try:
            app = pf_arnes.conectar('restituir_fisico_pf')
        except pf_arnes.PFNoDisponible as exc:
            print(f'sin DIgSILENT: {exc}')
            return 3
        informe, rc = reponer_desde_origen(app, args.proyecto, origen, simular=args.simular)
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding='utf-8')
        print(json.dumps({k: v for k, v in informe.items() if k != 'avisos'}, ensure_ascii=False)[:3000], flush=True)
        for a in informe.get('avisos') or []:
            print(f'  aviso: {a}', flush=True)
        return rc
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except (AttributeError, ValueError):
        pass
    lectura = json.loads(args.lectura.read_text(encoding='utf-8'))
    from convertersmartgrid.adaptadores import pf_arnes
    try:
        app = pf_arnes.conectar('restituir_fisico_pf')
    except pf_arnes.PFNoDisponible as exc:
        print(f'sin DIgSILENT: {exc}')
        return 3
    informe, rc = restituir(app, args.proyecto, lectura, simular=args.simular)
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in informe.items() if k != 'avisos'}, ensure_ascii=False)[:3000])
    for a in informe.get('avisos') or []:
        print(f'  aviso: {a}')
    return rc


if __name__ == '__main__':
    raise SystemExit(main())

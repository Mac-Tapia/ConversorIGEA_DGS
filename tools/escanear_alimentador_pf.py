#!/usr/bin/env python
"""Escanea alimentadores de un proyecto de DIgSILENT antes de recalibrar (spec 028).

Lee, sin escribir nada en la red, lo que tiene cada alimentador en «Sin proyecto» (el de su año, si el
plan lo trae): generadores con su barra, bancos, variaciones que no son del conversor y cargas
cuya demanda difiere de la última calibración. En Nasca (2026-10-28) el usuario pone a mano la
central y los bancos de NA295; con esto la web los ve y la calibración usa su barra.

    python tools/escanear_alimentador_pf.py --plan plan.json --output-json escaneo.json

El plan: ``project``, ``folder``, ``feeders``, ``anio_casos`` (opcional),
``ultima_calibracion`` por alimentador (opcional, 014:RF-10), ``tramos_dgs``, los tramos del
DGS aceptado, para decir cuáles son nuevos (RF-17), y ``abiertos_dgs``, lo que ese DGS deja
abierto, para reconocer las transferencias del operador (098:RF-9, RF-14).

Antes de leer deja activas en «Sin» y «Con proyecto» las variaciones propias del conversor (``Fichas_``, ``SED_NTP_``)
que una orden cortada dejara apagadas, y lo dice (083:RF-36); es lo mismo que haría la calibración al empezar
(083:RF-29). Las cargas que dejó a medias una orden interrumpida salen aparte y no como cambiadas a mano (083:RF-35).

Revisa además que cada equipo del operador esté en operación (028:RF-50, RF-52): en servicio, unido a barras en
servicio, con los interruptores de su celda cerrados, el banco con escalones y el regulador con su control. Con
``poner_en_operacion`` en el plan (lo pide la calibración antes de aplicar) corrige lo que se puede en una variación
propia ``Operacion_<sello>`` de «Sin proyecto»; sin él, solo lo dice. Un tramo o un seccionador no se corrige nunca:
abierto puede ser una maniobra del operador (028:RF-53).

Con ``--cancel-file`` para entre dos alimentadores y lo dice en el informe (028:RF-54); con ``--retomar`` y el
informe cortado del mismo plan (misma huella), no vuelve a leer los alimentadores que ese ya leyó (028:RF-55).

Códigos de salida: 0 bien, 1 error inesperado, 2 proyecto que no existe, 3 API de
PowerFactory no disponible.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / 'src'), str(RAIZ / 'tools')]
from _plural import cuenta  # noqa: E402

from convertersmartgrid.aplicacion.escaneo import CLASES_GENERADOR, origen_de, solo_su_ficha  # noqa: E402


def _variaciones(app) -> tuple[list[dict], dict[tuple[str, str], str]]:
    """Las variaciones del proyecto con su origen (RF-5) y, por objeto, la que lo graba."""
    from casos_pf import objetos_de_variacion

    carpeta = app.GetProjectFolder('scheme')
    activas = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
    filas, de_objeto = [], {}
    for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []):
        objetos = objetos_de_variacion(v)
        for clave in objetos:
            de_objeto.setdefault(clave, v.loc_name)
        filas.append({'variacion': v.loc_name, 'activa': v.loc_name in activas,
                      'objetos': len(objetos), **origen_de(v.loc_name)})
    return sorted(filas, key=lambda x: x['variacion']), de_objeto


def _generadores(alims, feeder: str, de_objeto: dict) -> list[dict]:
    """RF-2, RF-3: cada generador del alimentador con su barra, P y Q y de quién es."""
    from cargas_pf import _num

    filas = []
    for clase in CLASES_GENERADOR:
        for g in alims.objetos(feeder, clase):
            barra = getattr(getattr(g, 'bus1', None), 'cterm', None)
            variacion = de_objeto.get((clase, g.loc_name))
            p, q = _num(g, 'pgini'), _num(g, 'qgini')
            filas.append({'generador': g.loc_name, 'clase': clase,
                          'barra': getattr(barra, 'loc_name', None),
                          'kv': _num(barra, 'uknom') if barra is not None else None,
                          'p_kw': None if p is None else p * 1000.0,
                          'q_kvar': None if q is None else q * 1000.0,
                          'en_servicio': not int(getattr(g, 'outserv', 0) or 0),
                          'variacion': variacion, **origen_de(g.loc_name, variacion)})
    return sorted(filas, key=lambda x: (str(x['barra']), x['generador']))


#: 028:RF-46, T20: atributos del regulador leídos en DIgSILENT con el de LL203 (27-11): el tipo (``TypVoltreg``) da la
#: tensión y la corriente nominales de cada unidad en ``Un`` (kV) e ``In`` (A) y su potencia propia en ``Sn``, ya en kVA;
#: el elemento, la potencia de paso en ``Snom`` (kVA) y la corriente en ``Inom``. Los demás nombres, por si otra versión.
ATRIBUTOS_TENSION_UNIDAD = ('Un', 'Unom', 'unom', 'Ur')
ATRIBUTOS_CORRIENTE_UNIDAD = ('In', 'Inom', 'inom', 'Ir')
#: 028 T20: ``config`` del tipo; LL203 (27-11), puesto en estrella por el operador, da 2. Los demás códigos se dicen
#: tal cual, sin suponer su conexión.
CONFIGURACION_REGULADOR = {2: 'estrella'}


def _primero(obj, atributos: tuple[str, ...]) -> float | None:
    from cargas_pf import _num

    for a in atributos:
        v = None if obj is None else _num(obj, a)
        if v is not None:
            return v
    return None


def _barra(r, i: int, atributos: tuple[str, ...]):
    """La barra del lado ``i`` del regulador: ``GetNode`` y, si no, su cubículo. LL203 (27-11): no tiene ``bus1`` ni
    ``bus2``; ``GetNode(0)`` da la barra S y ``busl`` el cubículo del lado de carga."""
    try:
        nodo = r.GetNode(i)
    except Exception:  # noqa: BLE001 - otra versión sin ``GetNode``
        nodo = None
    if nodo is not None:
        return nodo
    cub = next((c for c in (getattr(r, a, None) for a in atributos) if c is not None), None)
    return getattr(cub, 'cterm', None)


def _reguladores(alims, feeder: str, de_objeto: dict) -> list[dict]:
    """028:RF-46: los reguladores de tensión del alimentador, con lo que no cuadra.

    LL203 (27-11): el operador puso a mano su regulador existente de 5 MW, en estrella, entre
    NODE_2010_330303_SEPALMAR y una barra nueva; el escaneo no lo veía. La tensión de la red es la de su barra S.
    """
    from cargas_pf import _num

    from convertersmartgrid.aplicacion.escaneo import revisar_regulador

    filas = []
    for r in alims.objetos(feeder, 'ElmVoltreg'):
        try:
            filas.append(_regulador(r, de_objeto, _num, revisar_regulador))
        except Exception as exc:  # noqa: BLE001 - un regulador ilegible no tumba el escaneo del alimentador (RF-8)
            filas.append({'regulador': getattr(r, 'loc_name', '?'), 'barra_s': None, 'barra_l': None,
                          'ur_unidad_kv': None, 'ir_a': None, 'control': None, 'en_servicio': True,
                          'origen': 'operador', 'avisos': [f'no se pudo leer: {type(exc).__name__}: {exc}']})
    return sorted(filas, key=lambda x: x['regulador'])


def _regulador(r, de_objeto: dict, _num, revisar_regulador) -> dict:
    """028:RF-46: un regulador con sus barras, su tipo y su revisión."""
    if True:
        tipo = getattr(r, 'typ_id', None)
        barras = {}
        for lado, i, attrs in (('s', 0, ('bus1', 'bush', 'busv')), ('l', 1, ('busl', 'bus2', 'buslv'))):
            b = _barra(r, i, attrs)
            barras[lado] = (getattr(b, 'loc_name', None), None if b is None else _num(b, 'uknom'))
        config = None if tipo is None else _num(tipo, 'config')
        # 028 T20: el flujo se lee en el lado de carga (``busl``); en LL203, 2,74 MW al 65 %.
        p = next((v for v in (_num(r, a) for a in ('m:Psum:busl', 'm:Psum:bus1')) if v is not None), None)
        sn, ntrcn = None if tipo is None else _num(tipo, 'Sn'), _num(r, 'ntrcn')
        variacion = de_objeto.get(('ElmVoltreg', r.loc_name))
        fila = {'regulador': r.loc_name, 'tipo': getattr(tipo, 'loc_name', None),
                'barra_s': barras['s'][0], 'kv_s': barras['s'][1],
                'barra_l': barras['l'][0], 'kv_l': barras['l'][1],
                'configuracion_codigo': config,
                'configuracion': CONFIGURACION_REGULADOR.get(int(config)) if config is not None else None,
                'ur_unidad_kv': _primero(tipo, ATRIBUTOS_TENSION_UNIDAD),
                'ir_a': _primero(tipo, ATRIBUTOS_CORRIENTE_UNIDAD),
                'sn_kva': sn,
                'snom_kva': _num(r, 'Snom'),
                'carga_pct': _num(r, 'c:loading'),
                'consigna_pu': _num(r, 'usetp'),
                'control': None if ntrcn is None else bool(ntrcn),
                'p_kw': None if p is None else p * 1000.0,
                'en_servicio': not int(getattr(r, 'outserv', 0) or 0),
                'variacion': variacion, **origen_de(r.loc_name, variacion)}
        fila['avisos'] = revisar_regulador(fila, kv_red=fila['kv_s'], carga_kw=fila['p_kw'])
        return fila


def _en_barra_de_cabecera(alims, feeder: str, de_objeto: dict) -> tuple[list[dict], list[dict]]:
    """RF-29: generadores y bancos en la barra de cabecera; el ``ElmFeeder`` empieza aguas abajo de ella.

    Van aparte de los del alimentador: una central en barra no parte el alimentador en dos zonas
    (022:RF-88). La misma barra sale en cada alimentador que cuelga de ella.
    """
    from cargas_pf import _num

    cubiculo = getattr(alims.elm.get(feeder), 'obj_id', None)
    barra = getattr(cubiculo, 'cterm', None)
    generadores, bancos = [], []
    if barra is None:
        return generadores, bancos
    for cub in barra.GetContents('*.StaCubic', 0) or []:
        obj = getattr(cub, 'obj_id', None)
        clase = obj.GetClassName() if obj is not None else ''
        if clase in CLASES_GENERADOR:
            p, q = _num(obj, 'pgini'), _num(obj, 'qgini')
            variacion = de_objeto.get((clase, obj.loc_name))
            generadores.append({'generador': obj.loc_name, 'clase': clase, 'barra': barra.loc_name,
                                'kv': _num(barra, 'uknom'), 'p_kw': None if p is None else p * 1000.0,
                                'q_kvar': None if q is None else q * 1000.0,
                                'en_servicio': not int(getattr(obj, 'outserv', 0) or 0),
                                'variacion': variacion, **origen_de(obj.loc_name, variacion)})
        elif clase == 'ElmShnt':
            escalon, pasos = _num(obj, 'qcapn'), _num(obj, 'ncapa') or 1.0
            variacion = de_objeto.get(('ElmShnt', obj.loc_name))
            bancos.append({'banco': obj.loc_name, 'barra': barra.loc_name, 'kv': _num(barra, 'uknom'),
                           'q_nominal_kvar': None if escalon is None else escalon * pasos * 1000.0,
                           'en_servicio': not int(getattr(obj, 'outserv', 0) or 0),
                           'variacion': variacion, **origen_de(obj.loc_name, variacion)})
    return sorted(generadores, key=lambda x: x['generador']), sorted(bancos, key=lambda x: x['banco'])


def _tramos_nuevos(alims, feeder: str, de_dgs: set[str], de_objeto: dict) -> list[dict]:
    """RF-17: los tramos del alimentador que no venían en el DGS aceptado."""
    from cargas_pf import _num

    filas = []
    for ln in alims.objetos(feeder, 'ElmLne'):
        if ln.loc_name in de_dgs:
            continue
        lados = [getattr(getattr(ln, f'bus{k}', None), 'cterm', None) for k in (1, 2)]
        variacion = de_objeto.get(('ElmLne', ln.loc_name))
        filas.append({'tramo': ln.loc_name, 'desde': getattr(lados[0], 'loc_name', None),
                      'hasta': getattr(lados[1], 'loc_name', None), 'km': _num(ln, 'dline'),
                      'en_servicio': not int(getattr(ln, 'outserv', 0) or 0), 'variacion': variacion,
                      **origen_de(ln.loc_name, variacion)})
    return sorted(filas, key=lambda x: x['tramo'])


def _tramos_cambiados(alims, feeder: str, de_dgs: set[str], de_objeto: dict) -> list[dict]:
    """RF-26: los tramos del DGS aceptado que graba una variación del operador.

    El operador actualiza en DIgSILENT tramos y ternas según lo instalado en campo (usuario,
    2026-10-28: «todas esas modificaciones manuales debe reconocerlas al momento de
    recalibrar»). Los nuevos ya salen en RF-17; estos son los del archivo que él cambió.
    Los de una variación del conversor («Fichas_», obras) no son suyos y no salen.
    """
    from cargas_pf import _num

    filas = []
    for ln in alims.objetos(feeder, 'ElmLne'):
        variacion = de_objeto.get(('ElmLne', ln.loc_name))
        if ln.loc_name not in de_dgs or variacion is None:
            continue
        if origen_de('', variacion)['origen'] != 'operador':
            continue
        filas.append({'tramo': ln.loc_name, 'variacion': variacion,
                      'tipo': getattr(getattr(ln, 'typ_id', None), 'loc_name', None),
                      'km': _num(ln, 'dline'),
                      'en_servicio': not int(getattr(ln, 'outserv', 0) or 0)})
    return sorted(filas, key=lambda x: x['tramo'])


def _num_o(obj, attr: str, factor: float = 1.0, nd: int = 4):
    v = getattr(obj, attr, None)
    return round(float(v) * factor, nd) if isinstance(v, (int, float)) else None


def _foto(alims, f: str) -> dict:
    """028:RF-45: lo que hay en el alimentador ``f`` en el caso activo, para compararlo con el otro caso."""
    from convertersmartgrid.aplicacion.escaneo import CLASES_FRENTE_AL_BASE

    foto = {}
    for clase in CLASES_FRENTE_AL_BASE:
        try:
            objetos = alims.objetos(f, clase)
        except Exception:  # noqa: BLE001 - una clase que el alimentador no da no impide comparar las demás
            objetos = []
        for o in objetos:
            servicio = not int(getattr(o, 'outserv', 0) or 0)
            if clase == 'ElmLne':
                tipo = getattr(o, 'typ_id', None)
                extremos = []
                for bus in ('bus1', 'bus2'):
                    cub = getattr(o, bus, None)
                    extremos.append(getattr(getattr(cub, 'cterm', None), 'loc_name', None))
                datos = {'tipo': getattr(tipo, 'loc_name', None), 'km': _num_o(o, 'dline'), 'en_servicio': servicio,
                         'ternas': _num_o(o, 'nlnum'), 'desde': extremos[0], 'hasta': extremos[1]}
            elif clase == 'ElmTr2':
                datos = {'tipo': getattr(getattr(o, 'typ_id', None), 'loc_name', None), 'en_servicio': servicio}
            elif clase in ('ElmLod', 'ElmLodlv'):
                datos = {'p_kw': _num_o(o, 'plini', 1000.0, 3), 'q_kvar': _num_o(o, 'qlini', 1000.0, 3),
                         'en_servicio': servicio}
            elif clase == 'ElmShnt':
                datos = {'en_servicio': servicio, 'pasos': _num_o(o, 'ncapa'), 'q_kvar': _num_o(o, 'qtotn', 1000.0, 3)}
            else:
                datos = {'cerrado': bool(int(getattr(o, 'on_off', 1) or 0))}
            foto[(clase, o.loc_name)] = datos
    return foto


def _sumar_frente_al_base(fila: dict, d: dict, de_objeto: dict | None = None) -> None:
    """028:RF-45: las diferencias con el «Caso base» que son del operador, en las columnas que ya pinta la web.

    Lo que graba una variación del conversor (``Fichas_``, ``SED_NTP_``…: en SM218, 26-11, cientos de «AA05003D →
    AA05003D_FICHA») no es del operador y no sale. Las cargas tampoco: en «Sin proyecto» las escribe la calibración
    (306 en SM218), y las que cambió el operador las dice la regla de la última calibración (014:RF-10). Un banco que
    ya está en la lista lleva la marca, sin repetirse.
    """
    de_objeto = de_objeto or {}

    def del_operador(clase: str, nombre: str) -> bool:
        return origen_de(nombre, de_objeto.get((clase, nombre)))['origen'] == 'operador'

    d = {**d,
         'tramos_nuevos': [t for t in d['tramos_nuevos'] if del_operador('ElmLne', t['tramo'])],
         # 028:RF-48: de la ficha del conversor es solo el paso de un tipo a su propia ficha («AA05003D →
         # AA05003D_FICHA»), y nada más; lo demás es del operador aunque lo grabe la variación de fichas. PA217
         # (Pisco, 2026-12-02): 26 tramos de la troncal con 2 cables en paralelo, grabados en «Fichas_», no salían.
         'tramos_cambiados': [t for t in d['tramos_cambiados'] if not solo_su_ficha(t['cambios'])],
         'tramos_quitados': [t for t in d['tramos_quitados'] if del_operador('ElmLne', t['tramo'])],
         'cargas_cambiadas': [],
         'bancos_nuevos': [b for b in d['bancos_nuevos'] if del_operador('ElmShnt', b['banco'])],
         'bancos_cambiados': [b for b in d['bancos_cambiados'] if del_operador('ElmShnt', b['banco'])],
         'sed_nuevas': [x for x in d.get('sed_nuevas', []) if del_operador('ElmTr2', x['sed'])],
         'sed_cambiadas': [x for x in d.get('sed_cambiadas', []) if del_operador('ElmTr2', x['sed'])],
         'maniobras_cambiadas': [m for m in d['maniobras_cambiadas']
                                 if del_operador('ElmCoup', m['maniobra']) and del_operador('StaSwitch', m['maniobra'])]}
    listados = {b.get('banco'): b for b in fila.get('bancos') or []}
    for b in d['bancos_nuevos']:
        if b['banco'] in listados:
            listados[b['banco']]['frente_al_caso_base'] = 'nuevo'
    d['bancos_nuevos'] = [b for b in d['bancos_nuevos'] if b['banco'] not in listados]
    ya = {t.get('tramo') for t in fila.get('tramos_nuevos') or []}
    fila['tramos_nuevos'] = list(fila.get('tramos_nuevos') or []) + [
        {**t, 'origen': 'frente al Caso base'} for t in d['tramos_nuevos'] if t['tramo'] not in ya]
    ya = {t.get('tramo') for t in fila.get('tramos_cambiados') or []}
    fila['tramos_cambiados'] = list(fila.get('tramos_cambiados') or []) + [
        {'tramo': t['tramo'], 'tipo': (t['cambios'].get('tipo') or (None, None))[1],
         'km': (t['cambios'].get('km') or (None, None))[1],
         'en_servicio': (t['cambios'].get('en_servicio') or (None, True))[1],
         'ternas': (t['cambios'].get('ternas') or (None, None))[1],                     # 028:RF-48
         'variacion': 'frente al Caso base: ' + ', '.join(f'{k} {a} → {b}' for k, (a, b) in t['cambios'].items()),
         'cambios': t['cambios']}
        for t in d['tramos_cambiados'] if t['tramo'] not in ya]
    fila['frente_al_caso_base'] = d

#: 028:RF-52: los equipos del operador que se revisan (RF-50), y por qué atributos se llega a la celda de cada lado.
LADOS_DE = {'ElmShnt': (('bus1',),), 'ElmLne': (('bus1',), ('bus2',)), 'ElmTr2': (('bushv', 'bus1'), ('buslv', 'bus2')),
            'ElmCoup': (('bus1',), ('bus2',)), 'ElmVoltreg': (('bus1', 'bush', 'busv'), ('busl', 'bus2', 'buslv'))}
CLASES_OPERACION = ('ElmShnt', 'ElmVoltreg', *CLASES_GENERADOR, 'ElmTr2', 'ElmLne', 'ElmCoup')
#: 028:RF-53: abiertos o fuera de servicio pueden ser una maniobra del operador (un punto de apertura, una
#: transferencia, 098): se dicen, nunca se corrigen solos.
CLASES_MANIOBRA = ('ElmLne', 'ElmCoup')
#: 028:RF-52: por debajo de esta tensión (p.u.) tras el flujo, la barra no tiene tensión.
SIN_TENSION_PU = 0.05
#: 028:RF-63: las correcciones que arreglan un dato mal escrito, no una decisión del operador; van también en una
#: recalibración.
CORRECCIONES_DE_DATO = ('ushnm',)


def _nuevos_frente_al_base(fila: dict) -> set[tuple[str, str]]:
    """028:RF-59: lo que está en «Sin proyecto» y no en el «Caso base» y es del operador (RF-45), por clase y nombre.

    EBCPA1_1 de PA111 (Pisco, 2026-12-07): puesto a mano, sin ninguna variación que lo grabe, salía «nuevo frente al
    Caso base» y de origen operador, pero la revisión de operación no lo miraba (``revisados: 0``) y su tensión
    fase-neutro (RF-58) quedaba sin corregir.
    """
    nuevos = {('ElmShnt', str(b.get('banco'))) for b in list(fila.get('bancos') or []) + list(fila.get('bancos_en_barra') or [])
              if b.get('frente_al_caso_base') == 'nuevo' and b.get('origen', 'operador') == 'operador'}
    d = fila.get('frente_al_caso_base') or {}
    nuevos |= {('ElmShnt', str(b.get('banco'))) for b in d.get('bancos_nuevos') or []}
    nuevos |= {('ElmTr2', str(x.get('sed'))) for x in d.get('sed_nuevas') or []}
    nuevos |= {('ElmLne', str(t.get('tramo'))) for t in d.get('tramos_nuevos') or []}
    return nuevos


def _del_operador(o, clase: str, de_objeto: dict, de_dgs: set[str],
                  nuevos: set[tuple[str, str]] = frozenset()) -> bool:
    """028:RF-52: un equipo es del operador si lo graba una variación suya, si es nuevo frente al «Caso base» sin ser
    del conversor (:func:`_nuevos_frente_al_base`), o si es un tramo que no venía en el DGS aceptado. Lo que trae el
    archivo sin variación es de la fuente: su estado lo decide ella, no se toca."""
    from convertersmartgrid.aplicacion.escaneo import PREFIJO_OPERACION

    variacion = de_objeto.get((clase, o.loc_name))
    if variacion is not None:
        # 028:RF-64: la variación ``Operacion_`` del escaneo solo graba equipos del operador; si se la tomara como del
        # conversor, lo que ella corrigió no se volvería a revisar. EBCIN114 de Ica (2026-12-12): quedaron a 10,39 kV y
        # el escaneo siguiente los saltaba (78 revisados de 80) en lugar de ponerlos a los 10 kV de su barra.
        if str(variacion).startswith(PREFIJO_OPERACION):
            return True
        return origen_de('', variacion)['origen'] == 'operador'
    if (clase, o.loc_name) in nuevos:
        return origen_de(o.loc_name)['origen'] == 'operador'
    return clase == 'ElmLne' and bool(de_dgs) and o.loc_name not in de_dgs \
        and origen_de(o.loc_name)['origen'] == 'operador'


def _ficha_operativa(o, clase: str) -> tuple[dict, list, list]:
    """028:RF-52: lo que :func:`revisar_operacion` necesita de un equipo, leído en DIgSILENT, con sus barras y los
    interruptores de sus celdas para poder corregirlos. Lo que no se puede leer queda en ``None`` y no se corrige."""
    from cargas_pf import _num, u_minima_de_fases

    from convertersmartgrid.aplicacion.escaneo import revisar_operacion

    barras, interruptores = [], []
    for i, attrs in enumerate(LADOS_DE.get(clase, (('bus1',),))):
        cub = next((c for c in (getattr(o, a, None) for a in attrs) if c is not None), None)
        barra = getattr(cub, 'cterm', None) if cub is not None else (
            _barra(o, i, attrs) if clase == 'ElmVoltreg' else None)
        barras.append(barra)
        if cub is not None:
            try:
                interruptores += list(cub.GetContents('*.StaSwitch') or [])
            except Exception:  # noqa: BLE001  # justificado: una celda sin interruptores legibles no se corrige;
                pass           # el equipo se revisa igual por su servicio y sus barras
    # 082:RF-29: la peor fase de cada barra del equipo.
    tensiones = [v for v in (u_minima_de_fases(b) for b in barras if b is not None) if v is not None]
    ficha = {'clase': clase, 'nombre': o.loc_name,
             'en_servicio': not int(getattr(o, 'outserv', 0) or 0),
             'conectado': all(b is not None for b in barras),
             'barras_en_servicio': all(not int(getattr(b, 'outserv', 0) or 0) for b in barras if b is not None),
             'interruptores_cerrados': (all(int(getattr(s, 'on_off', 1) or 0) for s in interruptores)
                                        if interruptores else None),
             'energizado': min(tensiones) > SIN_TENSION_PU if tensiones else None}
    if clase == 'ElmShnt':
        q = _num(o, 'qcapn')
        ficha.update(pasos_activos=_num(o, 'ncapa'), pasos_max=_num(o, 'ncapx'),
                     q_paso_kvar=None if q is None else q * 1000.0,
                     ushnm_kv=_num(o, 'ushnm'),                                                    # 028:RF-58
                     barra_kv=_num(barras[0], 'uknom') if barras and barras[0] is not None else None)
    elif clase == 'ElmVoltreg':
        n = _num(o, 'ntrcn')
        ficha['control'] = None if n is None else bool(n)
    revision = revisar_operacion(ficha)
    if clase in CLASES_MANIOBRA and revision['correcciones']:
        revision = {'correcciones': [], 'sin_arreglo': revision['sin_arreglo'] + [
            f'{m.rsplit(";", 1)[0]}; no se corrige solo: puede ser una maniobra del operador.'
            for _q, _v, m in revision['correcciones']]}
    return {**ficha, **revision}, barras, interruptores


def _corregir(o, barras: list, interruptores: list, correcciones: list) -> list[str]:
    """028:RF-52: aplica las correcciones de :func:`revisar_operacion` en la etapa que graba; devuelve sus motivos."""
    hechos = []
    for que, valor, motivo in correcciones:
        if que == 'barras':
            for b in barras:
                if b is not None and int(getattr(b, 'outserv', 0) or 0):
                    b.outserv = valor
        elif que == 'interruptores':
            for s in interruptores:
                if not int(getattr(s, 'on_off', 1) or 0):
                    s.on_off = valor
        else:                                                   # outserv, ncapa o ntrcn del propio equipo
            setattr(o, que, valor)
        hechos.append(motivo)
    return hechos


def _etapa_del_operador(app, o, clase: str):
    """028:RF-65: la etapa más reciente de una variación activa del operador que graba el equipo y vale a la hora del
    caso, o ``None``. Una etapa posterior a la hora del caso no se aplica: corregir en ella no cambiaría nada."""
    caso = app.GetActiveStudyCase()
    hora = int(getattr(caso, 'iStudyTime', 0) or 0)
    mejor = None
    for v in app.GetActiveNetworkVariations() or []:
        if origen_de('', v.loc_name)['origen'] != 'operador':
            continue
        for etapa in v.GetContents('*.IntSstage') or []:
            cuando = int(getattr(etapa, 'tAcTime', 0) or 0)
            if hora and cuando > hora:
                continue
            graba = any(x.GetClassName() == clase and x.loc_name == o.loc_name
                        for x in (etapa.GetContents('*', 1) or []))
            if graba and (mejor is None or cuando >= mejor[0]):
                mejor = (cuando, etapa)
    if mejor is not None:
        return mejor[1]
    # Un equipo de la red base (ninguna etapa lo graba) va a la etapa en que el operador graba sus cambios de «Sin
    # proyecto»: se aplica siempre, como todo lo que él hizo a mano. Ica (2026-12-12): EBCIN114, en la red base,
    # corregidos cinco veces en variaciones propias que DIgSILENT no aplicaba en la orden siguiente; el usuario: «las
    # modificaciones se hacen en el caso sin proyecto; sobre eso se hace la recalibración de P y Q».
    grabando = app.GetRecordingStage()
    padre = grabando.GetParent() if grabando is not None and hasattr(grabando, 'GetParent') else None
    if padre is None or origen_de('', getattr(padre, 'loc_name', ''))['origen'] != 'operador':
        return None
    if hora and int(getattr(grabando, 'tAcTime', 0) or 0) > hora:
        return None
    return grabando


def _grabando_en(app, etapa) -> bool:
    """028:RF-65: deja grabando la etapa del operador y dice si DIgSILENT la aceptó (manual de PF, 16.5: con otras
    etapas de la misma fecha puede negarse); si no, el equipo se corrige en una variación propia."""
    from cargas_pf import _misma

    if not _misma(app.GetRecordingStage(), etapa):
        try:
            etapa.Activate(1)
        except Exception:  # noqa: BLE001 - una etapa que no se deja grabar no tumba el escaneo: va a la variación propia
            return False
    return _misma(app.GetRecordingStage(), etapa)


def _antes_de_todos_los_casos(app, variacion, etapa) -> None:
    """028:RF-65: la etapa de la corrección, antes de la hora de todos los casos que llevan variaciones.

    Ica (2026-12-12): la hora de «Sin proyecto» pasaba del 28-10 al 16-10 entre corridas; cada etapa ``Operacion_`` se
    fechaba justo antes de la hora del momento y quedaba después de la siguiente, sin aplicarse: EBCIN114 seguían en
    6 kV tras cuatro escaneos y la calibración de IN112 e IN114 corría con ellos así. El «Caso base» no lleva ninguna
    variación (015) y no cuenta."""
    from cargas_pf import VENTANA_ETAPAS_S, fecha_de_etapa_nueva

    from convertersmartgrid.aplicacion.estudios_pf import CASO_BASE

    if etapa is None:
        return
    horas = [int(getattr(c, 'iStudyTime', 0) or 0)
             for c in (app.GetProjectFolder('study').GetContents('*.IntCase', 0) or []) if c.loc_name != CASO_BASE]
    horas = [h for h in horas if h > 0]
    if not horas:
        return
    # Cada recalibración adelanta 10⁶ s la hora de los casos que calibra (081:RF-100) y una orden cancelada la repone:
    # dos ventanas antes de la más temprana, ningún movimiento de una corrida la deja después de la hora de un caso.
    objetivo = min(horas) - 2 * VENTANA_ETAPAS_S
    if int(getattr(etapa, 'tAcTime', 0) or 0) <= objetivo:
        return
    etapa.tAcTime = fecha_de_etapa_nueva(app.GetProjectFolder('scheme'), objetivo + VENTANA_ETAPAS_S)
    variacion.Deactivate()                       # como en etapas_al_dia: DIgSILENT vuelve a mirar sus etapas
    variacion.Activate()


def _retirar_operacion_sin_efecto(app, corregidos: set[tuple[str, str]], salvo: str | None = None) -> list[str]:
    """028:RF-65: las variaciones ``Operacion_`` que solo graban equipos ya corregidos (en la etapa de su operador o en
    la variación nueva) se retiran: no cambiaban nada, y si alguna vez se aplicaran pondrían otro valor (Ica,
    2026-12-12: cuatro, una de ellas con los 10,39 kV de antes de RF-64). Lo que grabe otro equipo se queda."""
    from casos_pf import objetos_de_variacion

    from convertersmartgrid.aplicacion.escaneo import PREFIJO_OPERACION

    carpeta = app.GetProjectFolder('scheme')
    retiradas = []
    for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []):
        if not v.loc_name.startswith(PREFIJO_OPERACION) or v.loc_name == salvo:
            continue
        objetos = set(objetos_de_variacion(v))
        if objetos and objetos <= corregidos:
            v.Deactivate()
            v.Delete()
            retiradas.append(v.loc_name)
    return sorted(retiradas)


def _operacion(app, alims, feeders: list[str], de_objeto: dict, de_dgs: set[str], plan: dict, informe: dict,
               es_sin: bool) -> None:
    """028:RF-50, RF-52: los equipos del operador revisados y, si el plan lo pide, puestos en operación.

    Pisco (usuario, 2026-12-03): «el conversor debe revisar los elementos integrados manualmente en DIgSILENT, que
    estén bien operativos; si no están, debe corregirlos». Las reglas (``revisar_operacion``) son universales: solo la
    clase y el estado, sin nombres. Repetirlo no duplica nada: lo ya corregido sale en operación y no se toca.
    """
    from cargas_pf import crear_variacion, flujo_de_carga

    from convertersmartgrid.aplicacion.escaneo import PREFIJO_OPERACION

    por_corregir, revisados, sin_arreglo = [], 0, []
    for f in feeders:
        fila = informe['alimentadores'].get(f) or {}
        if f not in alims.elm or fila.get('error'):
            continue
        propia = {'revisados': 0, 'correcciones': [], 'sin_arreglo': []}
        nuevos = _nuevos_frente_al_base(fila)
        for clase in CLASES_OPERACION:
            try:
                objetos = alims.objetos(f, clase)
            except Exception as exc:  # noqa: BLE001 - una clase que el alimentador no da no impide revisar las demás
                informe['avisos'].append(f'{f}: no se leyeron sus {clase}: {type(exc).__name__}: {exc}')
                continue
            for o in objetos:
                if not _del_operador(o, clase, de_objeto, de_dgs, nuevos):
                    continue
                try:
                    ficha, barras, interruptores = _ficha_operativa(o, clase)
                except Exception as exc:  # noqa: BLE001 - un equipo ilegible se dice y no tumba el escaneo (RF-8)
                    propia['sin_arreglo'].append(f'{o.loc_name}: no se pudo revisar ({type(exc).__name__}: {exc}).')
                    continue
                propia['revisados'] += 1
                propia['correcciones'] += [m for _q, _v, m in ficha['correcciones']]
                # 028:RF-63: el dato corregido cambia la red: este alimentador se recalibra aunque su huella sea la misma.
                propia.setdefault('correcciones_de_dato', []).extend(
                    m for q, _v, m in ficha['correcciones'] if q in CORRECCIONES_DE_DATO)
                propia['sin_arreglo'] += ficha['sin_arreglo']
                if ficha['correcciones']:
                    por_corregir.append((o, barras, interruptores, ficha['correcciones']))
        fila['operacion'] = propia
        revisados += propia['revisados']
        sin_arreglo += [f'{f}: {m}' for m in propia['sin_arreglo']]
    resumen = {'revisados': revisados, 'por_corregir': len(por_corregir), 'corregidos': [], 'sin_arreglo': sin_arreglo,
               'variacion': None}
    informe['operacion'] = resumen
    if not por_corregir:
        return
    if not plan.get('poner_en_operacion') and plan.get('corregir_datos'):
        # 028:RF-63: en una recalibración no se toca lo que decide el operador (servicio, celdas, escalones; 101:RF-21),
        # pero sí el dato mal escrito: la tensión fase-neutro de un banco (RF-58) no es una maniobra. Ica (2026-12-12):
        # EBCIN114_1 y EBCIN114_2(1) con 6 kV en barras de 10 kV entregaban 2,8 veces sus 450 kvar; el escaneo lo veía,
        # la calibración no lo corregía por ser recalibración y la Q de IN112 e IN114 quedaba calibrada con ese error.
        solo_datos = []
        for o, barras, interruptores, correcciones in por_corregir:
            datos = [c for c in correcciones if c[0] in CORRECCIONES_DE_DATO]
            if datos:
                solo_datos.append((o, barras, interruptores, datos))
        decisiones = len(por_corregir) - len(solo_datos)
        if decisiones:
            informe['avisos'].append(f'{decisiones} equipos del operador no están en operación; en una recalibración '
                                     'no se cambia lo que decide el operador: revíselos en DIgSILENT.')
        por_corregir = solo_datos
        resumen['por_corregir'] = len(por_corregir)
        if not por_corregir:
            return
    elif not plan.get('poner_en_operacion'):
        informe['avisos'].append(f'{len(por_corregir)} equipos del operador no están en operación; la calibración los '
                                 'corrige antes de aplicar.')  # 028:RF-50
        return
    if not es_sin:
        # El «Caso base» es el DGS tal cual (015): sin «Sin proyecto» no hay dónde corregir sin tocarlo.
        informe['avisos'].append('Sin «Sin proyecto» no se corrige la operación de los equipos del operador: el «Caso '
                                 'base» no se toca.')
        return
    previa = app.GetRecordingStage()
    try:
        # 028:RF-65: lo que graba una etapa del operador se corrige en esa etapa. EBCIN114 de Ica (2026-12-12): los creó
        # el operador en su etapa «EBC», con la misma fecha que la del caso; la etapa ``Operacion_`` del escaneo tenía
        # esa misma fecha, DIgSILENT aplicaba la del operador encima y los bancos seguían en 6 kV tras tres escaneos.
        resto, etapas, en_su_etapa = [], [], set()
        for item in por_corregir:
            clase = item[0].GetClassName()
            etapa = _etapa_del_operador(app, item[0], clase)
            if etapa is not None and _grabando_en(app, etapa):
                resumen['corregidos'] += _corregir(*item)
                etapas.append(etapa.loc_name)
                en_su_etapa.add((clase, item[0].loc_name))
            else:
                resto.append(item)
        if etapas:
            resumen['etapas_del_operador'] = sorted(set(etapas))
            resumen['retiradas'] = _retirar_operacion_sin_efecto(app, en_su_etapa)
        if resto:
            sello = str(plan.get('stamp') or time.strftime('%Y%m%d_%H%M%S'))
            variacion, etapa = crear_variacion(app, f'{PREFIJO_OPERACION}{sello}', 'operacion')
            resumen['variacion'] = variacion.loc_name
            for o, barras, interruptores, correcciones in resto:
                resumen['corregidos'] += _corregir(o, barras, interruptores, correcciones)
            _antes_de_todos_los_casos(app, variacion, etapa)
            resumen['retiradas'] = sorted(set(resumen.get('retiradas') or []) | set(_retirar_operacion_sin_efecto(
                app, {(o.GetClassName(), o.loc_name) for o, *_r in resto}, salvo=variacion.loc_name)))
        flujo = flujo_de_carga(app)
        resumen['flujo'] = {'converge': bool(flujo.get('converged', flujo.get('converge')))}
    finally:
        if previa is not None and app.GetRecordingStage() is not previa:
            try:
                previa.Activate(1)
            except Exception:  # noqa: BLE001 - la etapa del operador se devuelve si se puede; no tapa el resultado
                informe['avisos'].append('no se pudo devolver la grabación a la etapa que estaba grabando')


def _previo_que_vale(previo: dict | None, huella: str) -> dict:
    """028:RF-55: los alimentadores ya leídos por el escaneo cortado del mismo plan; de otro plan, ninguno."""
    if not isinstance(previo, dict) or previo.get('huella') != huella:
        return {}
    pendientes = set(previo.get('pendientes') or [])
    return {f: d for f, d in (previo.get('alimentadores') or {}).items()
            if isinstance(d, dict) and not d.get('error') and f not in pendientes}


def ejecutar(app, plan: dict, *, cancelado=lambda: False, previo: dict | None = None) -> tuple[dict, int]:
    """El escaneo de los alimentadores del plan. Devuelve (informe, código).

    ``cancelado`` se mira entre dos alimentadores (028:RF-54); ``previo``, el informe de un escaneo cortado del mismo
    plan, da los alimentadores que no se vuelven a leer (028:RF-55).
    """
    from ajuste_cabecera_pf import (bancos_instalados, cambios_manuales, cargas_dejadas_a_medias, cargas_sed,
                                    variaciones_del_conversor_activas)
    from cargas_pf import Alimentadores, activar_proyecto
    from casos_pf import anio_del_plan
    from casos_pf import caso as caso_del_sistema

    from convertersmartgrid.adaptadores.pf_arnes import huella_del_plan

    feeders = [str(f) for f in plan.get('feeders') or []]
    huella = huella_del_plan(plan)
    informe = {'project': plan.get('project'), 'feeders': feeders, 'caso': None,
               'alimentadores': {}, 'variaciones': [], 'avisos': [], 'huella': huella, 'cancelado': False}
    ya = _previo_que_vale(previo, huella)
    if ya:
        informe['retomados'] = sorted(ya)
        informe['avisos'].append(f"Retomado el escaneo cortado: {', '.join(sorted(ya))} ya estaban leídos.")
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    anio = anio_del_plan(plan)
    # 083:RF-36: lo que una orden cortada dejó apagado (``Fichas_``, ``SED_NTP_``) se enciende antes de leer, como al
    # empezar la calibración (083:RF-29): con ellas apagadas no se ven la central ni los bancos y el plan sale sin ellos.
    sin = caso_del_sistema(app, 'sin', anio)
    if sin is None and anio is not None:
        # 028:RF-1 (26-11): PA217 se escaneó en «Caso base» porque no tenía «Sin proyecto 2026»; los cambios del
        # operador estaban en su «Sin proyecto» sin año. Sin el del año, el que hay: primero el sin año, luego otro año.
        from casos_pf import NOMBRES, rol_de
        carpeta = app.GetProjectFolder('study')
        otros = [c for c in (carpeta.GetContents('*.IntCase') if carpeta else [])
                 if str(rol_de(c) or '').split('@')[0] == 'sin' or c.loc_name.startswith(NOMBRES['sin'])]
        sin = (caso_del_sistema(app, 'sin', None)
               or max(otros, key=lambda c: c.loc_name, default=None))
        if sin is not None:
            informe['avisos'].append(f'no hay «{NOMBRES["sin"]} {anio}»: se lee «{sin.loc_name}», el que tiene el '
                                     'proyecto.')
    encendidas = variaciones_del_conversor_activas(app, plan['project'], sin, caso_del_sistema(app, 'con', anio))
    if encendidas:
        informe['variaciones_encendidas'] = encendidas
        informe['avisos'].append('Variaciones del conversor que estaban apagadas, activas de nuevo antes de leer: '
                                 + ', '.join(encendidas) + '.')
    base = caso_del_sistema(app, 'base')
    fotos_base = {}
    if sin is not None and base is not None and sin is not base:
        # 028:RF-45: antes de leer «Sin proyecto», lo mismo en el «Caso base», donde el operador no cambia nada.
        base.Activate()
        try:
            app.GetFromStudyCase('ComLdf').Execute()
        except Exception as exc:  # noqa: BLE001 - sin flujo se lee lo que haya
            informe['avisos'].append(f'flujo del «Caso base» antes de comparar: {exc}')
        alims_base = Alimentadores(app, proyecto, feeders)
        fotos_base = {f: _foto(alims_base, f) for f in feeders if f in alims_base.elm}
        informe['comparado_con'] = base.loc_name
    caso = sin or base
    if caso is None:
        informe['avisos'].append('el proyecto no tiene «Sin proyecto» ni «Caso base»: se lee el caso activo')
    else:
        caso.Activate()
        informe['caso'] = caso.loc_name
    # Los ElmFeeder dan sus objetos con la última topología calculada (021:RF-38).
    try:
        app.GetFromStudyCase('ComLdf').Execute()
    except Exception as exc:  # noqa: BLE001 - sin flujo se lee lo que haya
        informe['avisos'].append(f'flujo antes de leer: {exc}')
    from cargas_pf import reguladores_sin_actuar

    parados = reguladores_sin_actuar(app)                                                        # 118:RF-88
    if parados:
        informe['avisos'].append(f"El flujo de «{informe.get('caso') or 'el caso activo'}» no mueve las tomas: "
                                 f"{', '.join(parados)} no regula. La calibración lo activa.")
    informe['variaciones'], de_objeto = _variaciones(app)
    alims = Alimentadores(app, proyecto, feeders)
    ultimas = plan.get('ultima_calibracion') or {}
    de_dgs = set(plan.get('tramos_dgs') or [])
    for i, f in enumerate(feeders):
        if cancelado():                                                     # 028:RF-54
            informe['cancelado'] = True
            informe['pendientes'] = feeders[i:]
            informe['avisos'].append(f"Cancelado: quedan sin leer {', '.join(feeders[i:])}; la próxima vez se retoma "
                                     'desde ellos.')
            return informe, 0
        if f in ya:                                                         # 028:RF-55
            informe['alimentadores'][f] = ya[f]
            continue
        if f not in alims.elm:                                              # RF-8
            informe['alimentadores'][f] = {'error': f'el alimentador {f} no está en el proyecto'}
            continue
        try:
            bancos = [{**b, **origen_de(b['banco'], de_objeto.get(('ElmShnt', b['banco'])))}
                      for b in bancos_instalados(alims, f)]
            cargas, _sin = cargas_sed(alims, f)
            # 083:RF-35: las que dejó a medias una orden interrumpida no son cambios del operador.
            a_medias, cortadas = cargas_dejadas_a_medias(plan['project'], f, cargas)
            cambiadas, _nombre = cambios_manuales(cargas, ultimas.get(f), a_medias=cortadas)
            en_barra = _en_barra_de_cabecera(alims, f, de_objeto)
            informe['alimentadores'][f] = {'generadores': _generadores(alims, f, de_objeto),
                                           'generadores_en_barra': en_barra[0], 'bancos_en_barra': en_barra[1],
                                           'bancos': bancos, 'cargas_cambiadas': cambiadas,
                                           'tramos_nuevos': _tramos_nuevos(alims, f, de_dgs, de_objeto)
                                           if de_dgs else [],
                                           'tramos_cambiados': _tramos_cambiados(alims, f, de_dgs,
                                                                                 de_objeto),
                                           'reguladores': _reguladores(alims, f, de_objeto)}     # RF-46
            if a_medias:
                informe['alimentadores'][f]['cargas_de_una_orden_cortada'] = a_medias
            if f in fotos_base:                                                   # 028:RF-45
                from convertersmartgrid.aplicacion.escaneo import diferencias_frente_al_base
                d = diferencias_frente_al_base(fotos_base[f], _foto(alims, f))
                _sumar_frente_al_base(informe['alimentadores'][f], d, de_objeto)
        except Exception as exc:  # noqa: BLE001 - un alimentador no tumba el escaneo (RF-8)
            informe['alimentadores'][f] = {'error': f'{type(exc).__name__}: {exc}'}
    _transferencias(app, alims, plan, informe)
    # 028:RF-50, RF-52: después de leerlos tal como los dejó el operador, sus equipos revisados y, si se pide, en operación.
    _operacion(app, alims, feeders, de_objeto, de_dgs, plan, informe, es_sin=sin is not None and caso is sin)
    return informe, 0


def _transferencias(app, alims, plan: dict, informe: dict) -> None:
    """098:RF-9: lo que está en un alimentador porque el operador se lo transfirió desde otro.

    CA191 y CHN192 (2026-11-07): con la parte transferida pasaron EBC_1, EBC_2 y EBC_3 a CHN192; sin decirlo, parecían
    bancos que el operador había puesto en CHN192, y los tramos nuevos de la transferencia, una ampliación suya.
    """
    from transferencia_operador_pf import equipos_de_las_zonas, leer_transferencias

    from convertersmartgrid.dominio.transferencia_operador import texto_de_zona

    try:
        zonas, _objs, frente = leer_transferencias(app, alims, plan, interesan=informe['feeders'])
    except Exception as exc:  # noqa: BLE001 - el escaneo sigue sin ellas (RF-8)
        informe['avisos'].append(f'transferencias del operador: {type(exc).__name__}: {exc}')
        return
    filas = []
    for z, equipos in zip(zonas, equipos_de_las_zonas(app, zonas)):
        filas.append({**z.resumen(), **equipos})
        informe['avisos'].append(texto_de_zona(z))
        destino = informe['alimentadores'].get(z.hacia) or {}
        for b in destino.get('bancos') or []:
            if b.get('banco') in equipos['bancos']:
                b['transferido_desde'] = z.desde
        for g in destino.get('generadores') or []:
            if g.get('generador') in equipos['generadores']:
                g['transferido_desde'] = z.desde
        abiertos = {r.nombre for r in z.abrir}
        for t in destino.get('tramos_nuevos') or []:
            if t.get('tramo') in abiertos:
                t['transferencia'] = {'desde': z.desde, 'hacia': z.hacia}
    informe['transferencias'] = filas
    if frente:
        informe['frente_a_la_fuente'] = frente                   # 098:RF-17, RF-18: particiones y ramas nuevas


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Escaneo de solo lectura de alimentadores en DIgSILENT: '
                                            'generadores, bancos, variaciones y cargas cambiadas (spec 028)')
    p.add_argument('--plan', required=True)
    p.add_argument('--output-json', required=True)
    p.add_argument('--cancel-file', help='Si aparece, no se empieza otro alimentador (028:RF-54)')
    p.add_argument('--retomar', help='Informe de un escaneo cortado del mismo plan: no se leen otra vez sus '
                                     'alimentadores (028:RF-55)')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    salida = Path(args.output_json)
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, cancelado_por, conectar

    previo = None
    if args.retomar and Path(args.retomar).is_file():
        try:
            previo = json.loads(Path(args.retomar).read_text(encoding='utf-8'))
        except ValueError:
            previo = None
    try:
        app = conectar('escanear_alimentador_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        informe, codigo = ejecutar(app, plan, cancelado=cancelado_por(args.cancel_file), previo=previo)
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito (008:RF-17)
        informe, codigo = {'project': plan.get('project'), 'error': repr(exc),
                           'traza': traceback.format_exc()}, 1
    salida.write_text(json.dumps(informe, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    for f, d in (informe.get('alimentadores') or {}).items():
        if d.get('error'):
            print(f"  {f}: {d['error']}", flush=True)
        else:
            nuevos, cambiados = len(d.get('tramos_nuevos') or []), len(d.get('tramos_cambiados') or [])
            print(f"  {f}: {cuenta(len(d['generadores']), 'generador', 'generadores')}, "
                  f"{cuenta(len(d['bancos']), 'banco', 'bancos')}, "
                  f"{cuenta(len(d['cargas_cambiadas']), 'carga cambiada', 'cargas cambiadas')}, "
                  f"{cuenta(nuevos, 'tramo nuevo', 'tramos nuevos')}, "
                  f"{cuenta(cambiados, 'cambiado', 'cambiados')} a mano", flush=True)
    op = informe.get('operacion') or {}
    for motivo in op.get('corregidos') or []:                                    # 028:RF-52
        print(f'  en operación: {motivo}', flush=True)
    for motivo in op.get('sin_arreglo') or []:
        print(f'  sin arreglo: {motivo}', flush=True)
    if informe.get('cancelado'):
        print(f"Escaneo cancelado: quedan {', '.join(informe.get('pendientes') or [])}", flush=True)
    print(f"Escaneo de {plan.get('project')}: código {codigo}")
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

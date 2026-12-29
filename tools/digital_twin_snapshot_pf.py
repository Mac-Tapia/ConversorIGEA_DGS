#!/usr/bin/env python
"""Lee el proyecto de DIgSILENT después de una acción, para el gemelo digital (spec 024).

Solo lectura: desactiva y vuelve a activar el proyecto, para que DIgSILENT relea lo que
quedó guardado y no lo que tenía en memoria el proceso que escribió (RF-27); activa el
caso pedido, ejecuta el flujo con lo activo y devuelve tensiones, cargabilidad de líneas y
transformadores, cabeceras y pérdidas, islas, tramos abiertos y la huella del trazado de
los elementos pedidos. No crea, borra ni modifica nada.

    python tools/digital_twin_snapshot_pf.py --plan plan.json --output-json lectura.json

El plan: ``{"project", "folder", "feeders": [...] (en su orden), "case": "con_proyecto",
"variaciones_esperadas": [...], "huellas_gps_de": [...], "native_action_context"}``.

Códigos de salida: 0 leído y convergido, 2 sin proyecto, sin caso o sin converger,
1 error inesperado, 3 sin API.
"""
from __future__ import annotations

import argparse
import json
import math
import traceback
from pathlib import Path

from cargas_pf import (_cerrado, activar_proyecto, clave_pf, escala_de_carga, flujo_de_carga, trazado_de,
                       variaciones_del_conversor_apagadas)
from estudios_pf import _num, medida

from convertersmartgrid.dominio.compat_pf import zip_estricto
from convertersmartgrid.dominio.comprobacion_fases import FASES_POR_PHTECH
from convertersmartgrid.dominio.fases_grafo import letras_de_barras, letras_de_carga, potencia_por_fase
from convertersmartgrid.adaptadores.digital_twin.contratos_fisicos import (
    APROXIMACIONES,
    CLASES_NO_REPRESENTADAS,
    CONTROLES_LDF,
    MODOS_PQ,
    REPRESENTACION,
    UNIDADES,
    VERSION_GRAFO,
)
from convertersmartgrid.adaptadores.digital_twin.flujo import (
    CLASES_DE_CARGA,
    banco_s_1pu,
    linea_pi,
    terminos_de_cargas,
    transformador_pi,
)
from convertersmartgrid.adaptadores.digital_twin.native_snapshot import (
    componentes,
    huella_gps,
    identidad_nativa,
)
from convertersmartgrid.adaptadores.oraculo import UK_REGULADOR_PCT
from convertersmartgrid.dominio.native_action import native_action_block_report

#: 115:RF-7 (e): ``ctech`` del ElmShnt, en el orden de DGS_Documentation p. 55.
TECNOLOGIAS_BANCO = ("3PH-'D'", "3PH-'Y'", "3PH-'YN'", "2PH-'Y'", "2PH-'YN'", '1PH PH-PH', '1PH PH-N', '1PH PH-E')
#: 115:RF-7 (d): lo que se lee de una carga de BT o de MT y de su tipo, con los nombres de DIgSILENT (LVLoad, MVLoad).
ATRIBUTOS_CARGA_BT_MT = ('iopt_inp', 'slini', 'plini', 'qlini', 'coslini', 'ulini', 'ilini', 'scale0', 'NrCust',
                         'UtilFactor', 'pnight', 'pf_recap', 'sgini', 'cosgini', 'gscale', 'lnepos')
ATRIBUTOS_TIPO_BT = ('Smax', 'ginf', 'cosphi')
#: 082:RF-43: lo que se lee del tipo de un transformador y de una línea (con los nombres del catálogo de la 115) y viaja en
#: ``tipo`` para que los rasgos de csg2 (``rasgos.py``) tomen la potencia y las pérdidas del dato y no de la ficha.
ATRIBUTOS_TIPO_TR2 = ('strn', 'uktr', 'pcutr', 'pfe', 'curmg', 'dutap', 'ntpmn', 'ntpmx')
ATRIBUTOS_TIPO_LNE = ('rline', 'xline', 'bline', 'sline', 'nlnph')
#: 082:RF-80, RF-81: dónde deja DIgSILENT el estado que calculó su control, en el orden en que se buscan. El catálogo de la
#: 115 da ``c:nntap`` como «posición de toma tras el control» del ElmTr2; el regulador tiene una toma por unidad
#: (``nntap1..3``) y en el flujo equilibrado se mueven juntas (TechRef StepVoltageRegulator p.5 y p.16). El escalón del
#: banco tras su controlador (Shunt §2 p.29-32) va por el mismo prefijo. Los nombres los confirma en DIgSILENT 082 T25: uno
#: que no se lea deja el estado efectivo en ``None`` y el episodio bloqueado, nunca la posición escrita por la calculada.
TOMA_EFECTIVA_TR2 = ('c:nntap',)
TOMA_EFECTIVA_REGULADOR = ('c:nntap1', 'c:nntap')
ESCALON_EFECTIVO = ('c:ncapa',)
#: 082:RF-82: los cubículos de cada lado del regulador. LL203 (27-11) no tiene ``bus1`` ni ``bus2``: ``GetNode(0)`` da la
#: barra de fuente y ``busl`` el cubículo de carga (como ``tools/escanear_alimentador_pf.py``, 028:RF-46).
LADOS_REGULADOR = (('bus1', 'bush', 'busv'), ('busl', 'bus2', 'buslv'))
#: Las aproximaciones que deja de hacer el gemelo cuando el grafo trae lo del TechRef (115:RF-7 a y b).
SIN_SUSCEPTANCIA, SIN_MAGNETIZACION = APROXIMACIONES[0], APROXIMACIONES[1]

#: Caso del episodio → nombre del caso de estudio que deja la spec 011.
CASOS = {'caso_base': 'Caso base', 'sin_proyecto': 'Sin proyecto', 'con_proyecto': 'Con proyecto',
         'cargas_nuevas': 'Cargas nuevas'}


def _caso(app, nombre: str, anio=None):
    """El caso pedido; con año, el de ese año («Sin proyecto 2025», spec 025): el otro es otra demanda."""
    carpeta = app.GetProjectFolder('study')
    buscado = f'{nombre} {anio}' if anio else nombre
    return next((c for c in (carpeta.GetContents('*.IntCase') if carpeta else [])
                 if c.loc_name == buscado), None)


def caso_nativo(app, proyecto, caso, rol) -> dict:
    """045:RF-1: el rol con la identidad del caso activo en DIgSILENT, no solo lo que pidió el plan."""
    raiz = clave_pf(proyecto)
    return {'rol': rol, 'nombre': caso.loc_name, 'id': identidad_nativa('IntCase', clave_pf(caso), raiz)}


def contexto_del_plan(plan: dict) -> dict:
    """Lo que dice el plan del caso; lo que no dice queda en ``None``, sin suponer."""
    return {'year': plan.get('anio_casos'), 'period': plan.get('periodo'),
            'criterio_fijas': plan.get('criterio_fijas'), 'profile_hash': plan.get('profile_hash')}


def _version(app) -> str | None:
    try:
        return str(app.GetVersion())
    except Exception:  # noqa: BLE001, S110 - la versión es opcional; se busca en el módulo
        pass
    # PF 2024 no tiene ``GetVersion`` en la aplicación: todas las lecturas del 2026-11-07 (CA191 + PE194)
    # salían sin versión, aunque el módulo dice «24.0.2» (lo que lee ``protecciones_pf.py``).
    # El módulo ya lo importó ``pf_arnes.conectar``; con el doble de las pruebas no está y no hay versión.
    import sys

    version = getattr(sys.modules.get('powerfactory'), '__version__', None)
    return str(version) if version else None


def _estados(app, nombres: set[str]) -> dict[str, dict]:
    """En servicio y cerrado de los interruptores, acopladores y líneas pedidos por nombre.

    Desde la spec 021 los seccionadores y fusibles son ``StaSwitch`` dentro de un cubículo:
    no son tramos, así que su estado se pide aparte (la frontera de IN191–TA295 se corrige
    cerrando un seccionador).
    """
    out = {}
    if not nombres:
        return out
    for clase in ('StaSwitch', 'ElmCoup', 'ElmLne'):
        for o in app.GetCalcRelevantObjects(f'*.{clase}'):
            if o.loc_name in nombres:
                en_servicio = not int(getattr(o, 'outserv', 0) or 0)
                cerrado = en_servicio and int(getattr(o, 'on_off', 1) or 0) != 0
                out[o.loc_name] = {'clase': clase, 'en_servicio': en_servicio, 'cerrado': cerrado}
    return out


def _red(app, raiz: str) -> tuple[list[str], list[tuple[str, str, bool]], list[str], dict]:
    """Barras, tramos (líneas y acopladores con su estado), tramos abiertos y, por barra,
    su nombre y su tensión nominal."""
    barras = list(app.GetCalcRelevantObjects('*.ElmTerm'))
    ids = [identidad_nativa('ElmTerm', clave_pf(b), raiz) for b in barras]
    info = {i: {'nombre': b.loc_name, 'kv': _num(b, 'uknom')} for i, b in zip_estricto(ids, barras)}
    extremos: dict[str, list] = {}
    objetos = {}
    for barra, ident in zip_estricto(barras, ids):
        for cub in barra.GetContents('*.StaCubic') or []:
            o = getattr(cub, 'obj_id', None)
            if o is None or o.GetClassName() not in ('ElmLne', 'ElmCoup'):
                continue
            clave = clave_pf(o)
            objetos[clave] = o
            extremos.setdefault(clave, []).append((ident, cub))
    tramos, abiertos = [], []
    for clave, lados in sorted(extremos.items()):
        if len(lados) != 2:
            continue
        o = objetos[clave]
        cerrado = _cerrado(o, [c for _, c in lados])
        tramos.append((lados[0][0], lados[1][0], cerrado))
        if not cerrado:
            abiertos.append(identidad_nativa(o.GetClassName(), clave, raiz))
    return ids, tramos, abiertos, info


def ejecutar(app, plan: dict) -> tuple[dict, int]:
    """Lectura nativa tras reabrir. Devuelve (lectura, código)."""
    lectura = {'project': plan['project'], 'folder': plan.get('folder'),
               'feeders': list(plan.get('feeders') or []), 'pf_version': None,
               'reopen_verified': False, 'topologia': {}, 'flujo': None, 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**lectura, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    # Reabrir: lo que cuenta es lo guardado en la base de DIgSILENT (RF-27).
    proyecto.Deactivate()
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**lectura, 'error': 'el proyecto no se pudo volver a activar'}, 2
    nombre_caso = CASOS.get(plan.get('case') or '', plan.get('case'))
    if nombre_caso:
        caso = _caso(app, nombre_caso, plan.get('anio_casos'))
        if caso is None:
            return {**lectura, 'error': f'el proyecto no tiene el caso «{nombre_caso}»'}, 2
        caso.Activate()
        lectura['caso_nativo'] = caso_nativo(app, proyecto, caso, plan.get('case'))
    lectura['contexto'] = contexto_del_plan(plan)
    lectura['pf_version'] = _version(app)
    variaciones = sorted(v.loc_name for v in (app.GetActiveNetworkVariations() or []))
    esperadas = set(plan.get('variaciones_esperadas') or [])
    lectura['reopen_verified'] = esperadas <= set(variaciones)
    if not lectura['reopen_verified']:
        lectura['avisos'].append('tras reabrir faltan variaciones esperadas: '
                                 f'{sorted(esperadas - set(variaciones))}')
    escenario = app.GetActiveScenario()
    raiz = clave_pf(proyecto)
    barras, tramos, abiertos, info = _red(app, raiz)
    huellas = {}
    pedidos = set(plan.get('huellas_gps_de') or [])
    for ln in app.GetCalcRelevantObjects('*.ElmLne'):
        if ln.loc_name in pedidos:
            huellas[ln.loc_name] = huella_gps(trazado_de(ln))
    lectura['topologia'] = {'variaciones_activas': variaciones,
                            'escenario': escenario.loc_name if escenario is not None else None,
                            'frontera': abiertos, 'componentes': componentes(barras, tramos),
                            'barras': info, 'huellas_gps': huellas,
                            'estados': _estados(app, set(plan.get('estados_de') or []))}

    # 008:RF-31: ``Fichas_``/``SED_NTP_`` apagadas, dicho sin encenderlas: tras una calibración no válida el servidor
    # apagaba ``SED_NTP_`` y aquí solo se leía «no converge tras reabrir» (2026-11-20).
    apagadas = variaciones_del_conversor_apagadas(app, plan['project'])
    if apagadas:
        lectura['variaciones_del_conversor_apagadas'] = apagadas
        lectura['avisos'].extend(x['aviso'] for x in apagadas)
    flujo = flujo_de_carga(app)
    if not flujo['converged']:
        # 086:RF-125, 024:RF-4: la red se lee igual (el grafo no depende del flujo; sus tensiones quedan en
        # ``None``) y la lectura dice que no converge: el episodio es «rejected» con esa causa. Sin el grafo,
        # una calibración imposible (19-11) iba a cuarentena con «la lectura no trae el grafo eléctrico».
        lectura['flujo'] = None
        lectura['flujo_converge'] = False
        lectura['avisos'].append('el flujo no converge tras reabrir')
        lectura['topologia']['grafo'] = grafo(app, proyecto, raiz, lectura['feeders'])
        return lectura, 2
    lectura['flujo_converge'] = True
    lectura['flujo'] = resultados(app, proyecto, raiz, lectura['feeders'])
    # 027:RF-1: con el grafo eléctrico, el episodio de cualquier calibración, obra o estudio
    # enseña al gemelo; los de Nasca y Chincha (2026-10-28) traían 4 067 tensiones y ningún
    # grafo, y solo entrenaban los escenarios de IN191–TA295.
    lectura['topologia']['grafo'] = grafo(app, proyecto, raiz, lectura['feeders'])
    return lectura, 0


# El grafo eléctrico del gemelo: aquí, y no en escenarios_pf, porque lo usan las dos
# herramientas y escenarios_pf ya importa de esta (027:RF-1).
def _id(obj, raiz: str) -> str:
    return identidad_nativa(obj.GetClassName(), clave_pf(obj), raiz)


def _barra(cub, raiz: str) -> str | None:
    barra = getattr(cub, 'cterm', None) or (cub.GetParent() if cub is not None else None)
    return _id(barra, raiz) if barra is not None else None


def _medido(obj, atributo: str) -> float | None:
    """Un resultado del flujo; ``None`` si no lo hay (el grafo también se lee sin flujo, ``solo_tramos``)."""
    try:
        return _num(obj, atributo)
    except Exception:  # noqa: BLE001 - la API lanza si el resultado no existe
        return None


def _faltan(valores: dict) -> list[str]:
    return [k for k, v in valores.items() if v is None]


def _comldf(app) -> dict:
    """045:RF-3: lo que pidió el flujo que dio las etiquetas; un ajuste que no se lee queda en ``None``."""
    ldf = app.GetFromStudyCase('ComLdf')
    return {k: (None if (v := getattr(ldf, k, None)) is None else int(v)) for k in CONTROLES_LDF}


def _central(g, raiz: str, nodos: dict) -> dict | None:
    """Una central con lo escrito y lo medido, sin que uno sustituya a otro (045:RF-3, RF-10)."""
    n = _barra(getattr(g, 'bus1', None), raiz)
    if n not in nodos:
        return None
    unidades = _num(g, 'ngnum')
    p, q = _num(g, 'pgini'), _num(g, 'qgini')
    faltan = _faltan({'pgini': p, 'qgini': q})
    escala = max(int(unidades or 1), 1)
    return {'id': _id(g, raiz), 'clase': g.GetClassName(), 'nodo': n,
            'en_servicio': not int(getattr(g, 'outserv', 0) or 0),
            'p_mw': None if p is None else p * escala, 'q_mvar': None if q is None else q * escala,
            'control': getattr(g, 'av_mode', None), 'usetp': _num(g, 'usetp'),
            'referencia': bool(int(getattr(g, 'ip_ctrl', 0) or 0)),
            'p_medida_mw': _medido(g, 'm:Psum:bus1'), 'q_medida_mvar': _medido(g, 'm:Qsum:bus1'),
            **({'faltan': faltan} if faltan else {})}


def _banco(sh, raiz: str, nodos: dict) -> dict | None:
    """Un banco con su escalón y lo que entrega medido (045:RF-10)."""
    n = _barra(getattr(sh, 'bus1', None), raiz)
    if n not in nodos:
        return None
    total, por_escalon, escalones = _num(sh, 'qtotn'), _num(sh, 'qcapn'), _num(sh, 'ncapa')
    q = total or (por_escalon * (escalones or 1.0) if por_escalon is not None else None)
    # 115:RF-7 (e): su tensión nominal, sus pérdidas y su tecnología; Bcap se define con ``ushnm``, no con la barra.
    ctech = _num(sh, 'ctech')
    tecnologia = TECNOLOGIAS_BANCO[int(ctech)] if ctech is not None and 0 <= int(ctech) < len(TECNOLOGIAS_BANCO) else None
    return {'id': _id(sh, raiz), 'clase': 'ElmShnt', 'nodo': n, 'en_servicio': not int(getattr(sh, 'outserv', 0) or 0),
            'q_mvar': q, 'escalones': escalones, 'q_medida_mvar': _medido(sh, 'm:Qsum:bus1'),
            # 082:RF-81: el escalón que dejó el controlador del banco, junto al escrito; la Q de ese escalón la pone
            # ``_estado_efectivo`` cuando se sabe si el flujo conmutó bancos.
            'escalon_efectivo': _primero_medido(sh, ESCALON_EFECTIVO), 'q_paso_mvar': por_escalon,
            'ushnm': _num(sh, 'ushnm'), 'tandc': _num(sh, 'tandc'), 'tecnologia': tecnologia,
            **({'faltan': ['qtotn o qcapn']} if q is None else {})}


def _par(y: complex) -> list[float]:
    return [y.real, y.imag]


def _it2p(cub) -> list[int]:
    """082:RF-19: qué fase de su barra toma cada fase del elemento (``StaCubic.it2p1..3``, 054:RF-3)."""
    return [int(v) if (v := _num(cub, f'it2p{k}')) is not None else k - 1 for k in (1, 2, 3)]


def _u_minima(b) -> float | None:
    """La tensión más baja de las fases de la barra (``m:u:A/B/C``); sin ellas, ``m:u``.

    082:RF-29: en el flujo desequilibrado ``m:u`` no es la de la peor fase, y con ella la corrección de 098:RF-30 se
    calibraba contra una tensión que la escalera no juzga.
    """
    fases = [u for f in 'ABC' if (u := _medido(b, f'm:u:{f}')) is not None and u > 0]
    return min(fases) if fases else _medido(b, 'm:u')


def _rama_de_linea(ln, cubs: list, tipo, raiz: str) -> dict:
    n = max(int(getattr(ln, 'nlnum', 1) or 1), 1)
    largo = _num(ln, 'dline')
    r, x, inom = _num(tipo, 'rline'), _num(tipo, 'xline'), _num(tipo, 'sline')
    # 082:RF-19: la secuencia cero del tipo (``rline0``/``xline0``, las que escribe ``dgs.py``): sin ella, un tramo de una
    # fase cae como uno trifásico; con ella, (2 + Z0/Z1) veces más.
    r0, x0 = _num(tipo, 'rline0'), _num(tipo, 'xline0')
    faltan = _faltan({'dline': largo, 'rline': r, 'xline': x})
    # 115:RF-7 (a): la admitancia en paralelo de la línea, la mitad en cada extremo (OverheadLineModels ec. 6, 7 y 9), en
    # siemens. Sin B' ni C' en el tipo no se sabe y la rama queda sin ella, con la aproximación declarada.
    b1, c1 = _num(tipo, 'bline'), _num(tipo, 'cline')
    paralelo = {}
    if b1 is not None or c1 is not None:
        _z, y = linea_pi(r or 0.0, x or 0.0, largo or 0.0, bline=b1, cline=c1, gline=_num(tipo, 'gline'),
                         tline=_num(tipo, 'tline'), nlnum=n, frnom=_num(tipo, 'frnom') or 50.0)
        paralelo = {'y_desde_s': _par(y / 2), 'y_hasta_s': _par(y / 2)}
    return {'id': _id(ln, raiz), 'clase': 'ElmLne', 'desde': _barra(cubs[0], raiz),
            'hasta': _barra(cubs[1], raiz), 'cerrada': _cerrado(ln, cubs),
            'r_ohm': (r or 0.0) * (largo or 0.0) / n, 'x_ohm': (x or 0.0) * (largo or 0.0) / n,
            **({'r0_ohm': r0 * (largo or 0.0) / n, 'x0_ohm': x0 * (largo or 0.0) / n} if r0 is not None and x0 is not None
               else {}),
            'inom_ka': (inom or 0.0) * n, 'km': largo or 0.0, 'fases': _num(tipo, 'nlnph'), **paralelo,
            'it2p_desde': _it2p(cubs[0]), 'it2p_hasta': _it2p(cubs[1]),
            **_atributos_del_tipo(tipo, ATRIBUTOS_TIPO_LNE),
            **({'faltan': faltan} if faltan else {})}


def _atributos_del_tipo(tipo, atributos: tuple[str, ...]) -> dict:
    """082:RF-43: ``{'tipo': {...}}`` con los atributos del tipo que tienen valor; nada si no tiene ninguno."""
    leidos = {a: v for a in atributos if (v := _num(tipo, a)) is not None}
    return {'tipo': leidos} if leidos else {}


def _rama_de_trafo(tr, hv, lv, tipo, raiz: str) -> dict:
    s, uh, ul = _num(tipo, 'strn'), _num(tipo, 'utrn_h'), _num(tipo, 'utrn_l')
    pcu, uk = _num(tipo, 'pcutr'), _num(tipo, 'uktr')
    faltan = _faltan({'strn': s, 'utrn_h': uh, 'utrn_l': ul, 'pcutr': pcu, 'uktr': uk})
    s, uh = s or 0.0, uh or 0.0
    z_base = uh * uh / s if s else 0.0
    # Las unidades en paralelo, como las ternas de una línea (074:RF-8): sin ellas, SM298 veía al 131 %
    # un transformador que DIgSILENT mide al 65 %.
    u = max(int(_num(tr, 'ntnum') or 1), 1)
    # 045:RF-4: la toma y si la mueve un control. Sin posición ni paso no se sabe la relación efectiva.
    posicion, paso = _num(tr, 'nntap'), _num(tipo, 'dutap')
    faltan += _faltan({'nntap': posicion, 'dutap': paso})
    if _num(tipo, 'dphitap'):
        faltan.append('el desfase por toma (dphitap) no está representado')
    r_ohm = (pcu or 0.0) / 1000 / s * z_base / u if s else 0.0
    x_ohm = (uk or 0.0) / 100 * z_base / u
    paralelo = {}
    if s and uk:
        # 115:RF-7 (b): xsc = √(zsc² − rsc²) (2-W-Transformer_3Phase ec. 4 a 6) y, si el tipo la trae, la rama
        # magnetizante (ec. 13 a 15) en π, en siemens referidos a utrn_h. Se tomaba x = uk: la resistencia contaba dos
        # veces en |z|, y sin curmg ni pfe la cabecera no veía la Q de vacío de cientos de SED.
        curmg, pfe = _num(tipo, 'curmg'), _num(tipo, 'pfe')
        reparto_r, reparto_x = _num(tipo, 'itrdr'), _num(tipo, 'itrdl')
        try:
            z, y_alta, y_baja = transformador_pi(s, uk, pcu or 0.0, curmg=curmg or 0.0, pfe=pfe or 0.0,
                                                 itrdr=0.5 if reparto_r is None else reparto_r,
                                                 itrdl=0.5 if reparto_x is None else reparto_x, ntnum=u)
        except ValueError as exc:
            faltan.append(str(exc))
        else:
            r_ohm, x_ohm = z.real * z_base, z.imag * z_base
            if curmg is not None and pfe is not None:
                paralelo = {'y_desde_s': _par(y_alta / z_base), 'y_hasta_s': _par(y_baja / z_base)}
    return {'id': _id(tr, raiz), 'clase': 'ElmTr2', 'desde': _barra(hv, raiz),
            'hasta': _barra(lv, raiz), 'cerrada': not int(getattr(tr, 'outserv', 0) or 0),
            'r_ohm': r_ohm, 'x_ohm': x_ohm, **paralelo, **_atributos_del_tipo(tipo, ATRIBUTOS_TIPO_TR2),
            'inom_ka': s / (3 ** 0.5 * uh) * u if uh else 0.0,
            'relacion': uh / (ul or uh) if uh else None, 'unidades': u, 'fases': _num(tipo, 'nt2ph'),
            # 082:RF-19: la conexión de cada devanado decide si pasa la secuencia cero y dónde va a tierra.
            **({'conexion': conexion} if all(conexion := [str(getattr(tipo, f'tr2cn_{k}', '') or '') for k in 'hl'])
               else {}),
            'it2p_desde': _it2p(hv), 'it2p_hasta': _it2p(lv),
            **({'u_desde_kv': uh, 'u_hasta_kv': ul} if uh and ul else {}),
            'toma': {'posicion': posicion, 'neutra': _num(tipo, 'nntap0'), 'paso_pct': paso,
                     'lado': _num(tipo, 'tap_side'), 'automatica': bool(int(getattr(tr, 'ntrcn', 0) or 0)),
                     'posicion_efectiva': _primero_medido(tr, TOMA_EFECTIVA_TR2)},                       # 082:RF-80
            **({'faltan': faltan} if faltan else {})}


def _primero_medido(obj, atributos: tuple[str, ...]) -> float | None:
    """El primer resultado del flujo que se lee de ``atributos``; ``None`` si ninguno."""
    return next((v for a in atributos if (v := _medido(obj, a)) is not None), None)


def _extremos_de_regulador(rg) -> list:
    """Las barras de fuente y de carga del regulador: ``GetNode`` y, si no, su cubículo (028:RF-46, LL203 del 27-11)."""
    barras = []
    for i, atributos in enumerate(LADOS_REGULADOR):
        try:
            barra = rg.GetNode(i)
        except Exception:  # noqa: BLE001 - otra versión, o el doble, sin ``GetNode``
            barra = None
        if barra is None:
            cub = next((c for c in (getattr(rg, a, None) for a in atributos) if c is not None), None)
            barra = None if cub is None else (getattr(cub, 'cterm', None) or cub.GetParent())
        barras.append(barra)
    return barras


def _rama_de_regulador(rg, raiz: str) -> dict | None:
    """082:RF-82: el regulador como rama de su barra de fuente a la de carga, con su relación efectiva.

    Era «no representado» y bloqueaba su episodio, y el gemelo nunca vio el control de tensión de un alimentador largo.
    La impedancia serie es la del tipo, X = uk·Un/In por fase con ``Un`` de cada unidad (082:RF-15) y R = pcu/In²; la
    toma va en el lado de carga, con el paso del rango del tipo entre la neutra y la máxima (TechRef StepVoltageRegulator
    p.1 y p.7-8). ``None`` si no se llega a sus dos barras o no tiene tipo: sin él no hay impedancia ni toma que
    representar, y el regulador vuelve a «no representado».
    """
    fuente, carga = _extremos_de_regulador(rg)
    tipo = getattr(rg, 'typ_id', None)
    if fuente is None or carga is None or tipo is None:
        return None
    un, in_a, rango = (_num(tipo, a) for a in ('Un', 'In', 'pcReg'))
    neutra, minimo, maximo = (_num(tipo, a) for a in ('nntap0', 'ntapmin', 'ntapmax'))
    posicion = _primero_medido(rg, ('nntap1', 'nntap'))
    faltan = _faltan({'Un': un, 'In': in_a, 'pcReg': rango, 'nntap0': neutra, 'ntapmax': maximo, 'nntap1': posicion})
    uk = _num(tipo, 'uk') or UK_REGULADOR_PCT
    pcu = _num(tipo, 'pcu') or 0.0
    pasos = (maximo - neutra) if maximo is not None and neutra is not None else None
    if pasos is not None and pasos <= 0:
        faltan.append('ntapmax no supera la toma neutra')
    kv_fuente, kv_carga = _num(fuente, 'uknom'), _num(carga, 'uknom')
    return {'id': _id(rg, raiz), 'clase': 'ElmVoltreg', 'desde': _id(fuente, raiz), 'hasta': _id(carga, raiz),
            'cerrada': not int(getattr(rg, 'outserv', 0) or 0),
            'r_ohm': pcu / in_a ** 2 if in_a else 0.0,
            'x_ohm': uk / 100.0 * un * 1000.0 / in_a if un and in_a else 0.0,
            'inom_ka': (in_a or 0.0) / 1000.0,
            **({'u_desde_kv': kv_fuente, 'u_hasta_kv': kv_carga} if kv_fuente and kv_carga else {}),
            'toma': {'posicion': posicion, 'neutra': neutra, 'minimo': minimo, 'maximo': maximo,
                     'paso_pct': rango / pasos if rango is not None and pasos else None, 'lado': 1,
                     'automatica': bool(int(getattr(rg, 'ntrcn', 0) or 0)),
                     'posicion_efectiva': _primero_medido(rg, TOMA_EFECTIVA_REGULADOR)},
            **({'faltan': faltan} if faltan else {})}


def _estado_efectivo(ramas: list[dict], bancos: list[dict], comldf: dict) -> None:
    """082:RF-80, RF-81: sin el control en el flujo, lo escrito es lo calculado; con él, solo lo que se leyó del flujo.

    Una toma o un banco sin control (o con ``iopt_at``/``iopt_asht`` apagados) quedan donde se escribieron, y así se dice;
    con el control encendido y sin resultado legible, el estado efectivo queda en ``None`` y ``validar_alcance_fisico``
    bloquea el episodio, porque la posición escrita no es la que calculó DIgSILENT.
    """
    for r in ramas:
        toma = r.get('toma')
        if toma is not None and toma.get('posicion_efectiva') is None and not (toma['automatica'] and comldf.get('iopt_at')):
            toma['posicion_efectiva'] = toma['posicion']
    for b in bancos:
        if b['escalon_efectivo'] is None and not comldf.get('iopt_asht'):
            b['escalon_efectivo'] = b['escalones']
        efectivo, escrito = b['escalon_efectivo'], b['escalones']
        # El escalón que no cambió da la Q escrita, la misma de la versión 3: un banco sin control se calcula igual.
        if efectivo is None or b['q_mvar'] is None:
            b['q_efectiva_mvar'] = None
        elif efectivo == (escrito or 0):
            b['q_efectiva_mvar'] = b['q_mvar']
        elif b['q_paso_mvar'] is not None:
            b['q_efectiva_mvar'] = b['q_paso_mvar'] * efectivo
        elif escrito:
            b['q_efectiva_mvar'] = b['q_mvar'] * efectivo / escrito
        else:
            b['q_efectiva_mvar'] = None
            b.setdefault('faltan', []).append('qcapn (la Q por escalón del escalón efectivo)')


def grafo(app, proyecto, raiz: str, feeders: list[str], factor: float = 1.0) -> dict:
    """Nodos y ramas en unidades físicas (kV, MW, Mvar, Ω, kA), con su alcance físico (045:RF-3).

    ``p_mw`` y ``q_mvar`` son la demanda neta de la barra; ``carga_*``, ``gen_*`` y ``banco_*``, sus
    partes. Lo que no se puede leer queda en ``None`` y en ``faltan``: un atributo a 0 dejaba una línea
    como acoplador sin decirlo, y una central fuera del grafo, como una carga que nadie compensaba.
    """
    nodos, fases_barra = {}, {}
    for b in app.GetCalcRelevantObjects('*.ElmTerm'):
        phtech = _num(b, 'phtech')
        fases_barra[_id(b, raiz)] = FASES_POR_PHTECH.get(int(phtech), 3) if phtech is not None else 3   # 082:RF-19
        nodos[_id(b, raiz)] = {'kv': _num(b, 'uknom'), 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False,
                               'carga_p_mw': 0.0, 'carga_q_mvar': 0.0, 'gen_p_mw': 0.0, 'gen_q_mvar': 0.0,
                               'banco_q_mvar': 0.0, 'banco_p_mw': 0.0,
                               'carga_p_efectiva_mw': None, 'carga_q_efectiva_mvar': None,
                               # 098:RF-30: la tensión del último flujo de DIgSILENT (la que mide la escalera), para
                               # que el oráculo se corrija con ella; ``None`` si se lee sin flujo.
                               'u_medida': _u_minima(b)}
    medida_p: dict[str, list] = {}
    medida_q: dict[str, list] = {}
    cargas_por_fase = []
    for c in app.GetCalcRelevantObjects('*.ElmLod'):
        if int(getattr(c, 'outserv', 0) or 0):
            continue
        n = _barra(getattr(c, 'bus1', None), raiz)
        if n in nodos:
            escala = escala_de_carga(c) * factor                                          # 082:RF-150
            p, q = (_num(c, 'plini') or 0.0) * escala, (_num(c, 'qlini') or 0.0) * escala
            nodos[n]['carga_p_mw'] += p
            nodos[n]['carga_q_mvar'] += q
            # 082:RF-19: cada fase de la carga. ``i_sym`` = 1 es desequilibrada y consume ``plinir/s/t``; si no, ``plini``
            # repartida entre sus fases (054:RF-4). Se reparte cuando ya se sepan las letras de su barra.
            cub = getattr(c, 'bus1', None)
            por_fase = None
            if int(_num(c, 'i_sym') or 0) == 1:
                por_fase = [((_num(c, f'plini{f}') or 0.0) * escala, (_num(c, f'qlini{f}') or 0.0) * escala) for f in 'rst']
            cargas_por_fase.append((n, p, q, por_fase, int(_num(cub, 'nphase') or 3), _it2p(cub)))
            medida_p.setdefault(n, []).append(_medido(c, 'm:Psum:bus1'))
            medida_q.setdefault(n, []).append(_medido(c, 'm:Qsum:bus1'))
    cargas_fuera = _cargas_de_bt_y_mt(app, raiz, nodos, factor, medida_p, medida_q)
    # 015:RF-49: lo escrito no es lo consumido (CA191 escribía 3677 kW y consumía 2686). Se guardan las dos.
    for n, valores in medida_p.items():
        if all(v is not None for v in valores):
            nodos[n]['carga_p_efectiva_mw'] = sum(valores)
    for n, valores in medida_q.items():
        if all(v is not None for v in valores):
            nodos[n]['carga_q_efectiva_mvar'] = sum(valores)
    comldf = _comldf(app)
    bancos = [b for sh in app.GetCalcRelevantObjects('*.ElmShnt') if (b := _banco(sh, raiz, nodos))]
    _estado_efectivo([], bancos, comldf)
    sin_rama: dict[str, list[str]] = {}
    for b in bancos:
        # 082:RF-81: la barra suma la Q del escalón que dejó el flujo; sin él (control sin resultado legible), la escrita,
        # y el episodio queda bloqueado por ``validar_alcance_fisico``.
        q_banco = b['q_efectiva_mvar'] if b['q_efectiva_mvar'] is not None else b['q_mvar']
        if b['en_servicio'] and q_banco is not None:
            # 115:RF-7 (e): lo que da a 1 p.u. de su barra, Qcap·(Un/ushnm)² y sus pérdidas Bcap·tandc (Shunt p.8-10):
            # un banco de 10,5 kV en una barra de 10 kV da el 91 %, no el 100 %. Sin ``ushnm``, el de la barra.
            kv = nodos[b['nodo']]['kv']
            un = b['ushnm'] or kv or 1.0
            try:
                s = banco_s_1pu(q_banco, un, kv or un, tandc=b['tandc'] or 0.0, tecnologia=b['tecnologia'] or '')
            except ValueError:
                sin_rama.setdefault('ElmShnt', []).append(b['id'])
                continue
            nodos[b['nodo']]['banco_q_mvar'] += -s.imag
            nodos[b['nodo']]['banco_p_mw'] += s.real
    generadores = []
    for clase in ('ElmGenstat', 'ElmSym'):
        generadores += [g for o in (app.GetCalcRelevantObjects(f'*.{clase}') or []) if (g := _central(o, raiz, nodos))]
    for g in generadores:
        # La central que inyecta lo escrito resta de la demanda; la de referencia es una fuente, y otra
        # (control de tensión) la rechaza ``validar_alcance_fisico``.
        if g['en_servicio'] and not g['referencia'] and g['control'] in MODOS_PQ:
            nodos[g['nodo']]['gen_p_mw'] += g['p_mw'] or 0.0
            nodos[g['nodo']]['gen_q_mvar'] += g['q_mvar'] or 0.0
    redes = list(app.GetCalcRelevantObjects('*.ElmXnet'))
    fuentes_info = []
    # La consigna de tensión de cada red externa: IN191 está a 1,02 p.u. y TA295 a 1,00, y sin
    # ella el oráculo tenía que adivinar el nivel de toda la red (024, 2026-10-22).
    for x in redes:
        f = _barra(getattr(x, 'bus1', None), raiz)
        if f not in nodos:
            continue
        if (u := _num(x, 'usetp')) is not None:
            nodos[f]['v_pu'] = u
        nodos[f]['angulo_deg'] = _num(x, 'phiini')
        nodos[f]['fuente'] = True
        fuentes_info.append({'id': _id(x, raiz), 'clase': 'ElmXnet', 'nodo': f, 'v_pu': nodos[f].get('v_pu'),
                             'angulo_deg': nodos[f]['angulo_deg'], 'modo': getattr(x, 'bustp', None),
                             'p_medida_mw': _medido(x, 'm:Psum:bus1'), 'q_medida_mvar': _medido(x, 'm:Qsum:bus1')})
    for g in generadores:
        if g['en_servicio'] and g['referencia']:
            nodos[g['nodo']].update(fuente=True, angulo_deg=nodos[g['nodo']].get('angulo_deg'))
            if g['usetp'] is not None:
                nodos[g['nodo']]['v_pu'] = g['usetp']
            fuentes_info.append({'id': g['id'], 'clase': g['clase'], 'nodo': g['nodo'], 'v_pu': g['usetp'],
                                 'angulo_deg': None, 'modo': 'referencia', 'p_medida_mw': g['p_medida_mw'],
                                 'q_medida_mvar': g['q_medida_mvar']})
    if not any(d['fuente'] for d in nodos.values()):
        # Sin red externa (el doble de pruebas), la fuente es la barra de cada cabecera; sin consigna,
        # ``validar_alcance_fisico`` lo dice.
        elms = {f.loc_name: f for f in proyecto.GetContents('*.ElmFeeder', 1)}
        for f in [_barra(getattr(elms[f], 'obj_id', None), raiz) for f in feeders if f in elms]:
            if f in nodos:
                nodos[f]['fuente'] = True
    for d in nodos.values():
        d['p_mw'] = d['carga_p_mw'] - d['gen_p_mw']
        d['q_mvar'] = d['carga_q_mvar'] - d['gen_q_mvar'] - d['banco_q_mvar']
    ramas = []
    for ln in app.GetCalcRelevantObjects('*.ElmLne'):
        tipo = getattr(ln, 'typ_id', None)
        cubs = [c for c in (getattr(ln, 'bus1', None), getattr(ln, 'bus2', None)) if c is not None]
        if tipo is None or len(cubs) != 2:
            sin_rama.setdefault('ElmLne', []).append(_id(ln, raiz))
            continue
        ramas.append(_rama_de_linea(ln, cubs, tipo, raiz))
    # Los acopladores (interruptores y seccionadores de barra): desde la spec 022 la cabecera
    # de cada alimentador es un interruptor en su SET. Sin ellos, de 2470 nodos de IN191–TA295
    # solo 91 quedaban unidos a una fuente (2026-10-22).
    for cp in app.GetCalcRelevantObjects('*.ElmCoup'):
        cubs = [c for c in (getattr(cp, 'bus1', None), getattr(cp, 'bus2', None)) if c is not None]
        if len(cubs) == 2:
            rama = {'id': _id(cp, raiz), 'clase': 'ElmCoup', 'desde': _barra(cubs[0], raiz),
                    'hasta': _barra(cubs[1], raiz), 'cerrada': _cerrado(cp, cubs),
                    'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0}
            # 114:RF-129: su uso (``aUsage``: interruptor, seccionador…), para que la regla de las maniobras (RF-111) lo
            # juzgue. Hasta el 2026-12-07 el gemelo no lo guardaba y todo acoplador pasaba por maniobra «sin uso que
            # conste», también uno que en DIgSILENT no es interruptor ni seccionador.
            uso = str(getattr(cp, 'aUsage', '') or '').strip()
            if uso:
                rama['uso'] = uso
            ramas.append(rama)
    for tr in app.GetCalcRelevantObjects('*.ElmTr2'):
        tipo = getattr(tr, 'typ_id', None)
        hv, lv = getattr(tr, 'bushv', None), getattr(tr, 'buslv', None)
        if tipo is None or hv is None or lv is None:
            sin_rama.setdefault('ElmTr2', []).append(_id(tr, raiz))
            continue
        ramas.append(_rama_de_trafo(tr, hv, lv, tipo, raiz))
    for rg in app.GetCalcRelevantObjects('*.ElmVoltreg') or []:
        rama = _rama_de_regulador(rg, raiz)
        if rama is None or rama['desde'] not in nodos or rama['hasta'] not in nodos:
            sin_rama.setdefault('ElmVoltreg', []).append(_id(rg, raiz))
            continue
        ramas.append(rama)
    _estado_efectivo(ramas, [], comldf)
    sin_letras = _letras_de_fase(nodos, fases_barra, ramas, cargas_por_fase)
    no_representados = {clase: ids for clase, ids in sin_rama.items()}
    equipos = {'ElmLne': sum(r['clase'] == 'ElmLne' for r in ramas), 'ElmCoup': sum(r['clase'] == 'ElmCoup' for r in ramas),
               'ElmTr2': sum(r['clase'] == 'ElmTr2' for r in ramas), 'ElmShnt': len(bancos),
               'ElmVoltreg': sum(r['clase'] == 'ElmVoltreg' for r in ramas),                     # 082:RF-82
               'central': len(generadores), 'ElmXnet': len(redes)}
    for clase in CLASES_NO_REPRESENTADAS:
        presentes = app.GetCalcRelevantObjects(f'*.{clase}') or []
        if presentes:
            no_representados[clase] = sorted(_id(o, raiz) for o in presentes)
    for c in cargas_fuera:
        no_representados.setdefault(c['clase'], []).append(c['id'])
    no_trifasicas = sum(1 for r in ramas if r.get('fases') is not None and r['fases'] < 3)
    return {'version': VERSION_GRAFO, 'unidades': UNIDADES, 'nodos': nodos, 'ramas': ramas,
            'bancos': bancos, 'generadores': generadores, 'fuentes': fuentes_info,
            'controles': {'comldf': comldf},
            'alcance_fisico': {'representacion': REPRESENTACION, 'equipos': equipos,
                               'no_representados': no_representados, 'cargas_no_representadas': cargas_fuera,
                               'aproximaciones': _aproximaciones(ramas, comldf),
                               'ramas_no_trifasicas': no_trifasicas, 'barras_sin_letras': sin_letras}}


def _letras_de_fase(nodos: dict, fases_barra: dict, ramas: list[dict], cargas: list) -> int:
    """082:RF-19: las letras de cada barra y rama y la carga de cada fase en el grafo; devuelve las barras sin letras.

    Pisco (2026-12-03): 1 057 ramas de una o dos fases sin saber en cuál, y el oráculo equilibrado daba la mitad de la caída
    de DIgSILENT. Una barra a la que no se llega desde una trifásica se deja «ABC» y se cuenta.
    """
    entrada = [{'id': r['id'], 'clase': r['clase'], 'desde': r['desde'], 'hasta': r['hasta'],
                'n': int(r.get('fases') or 3), 'it2p_desde': r.get('it2p_desde'), 'it2p_hasta': r.get('it2p_hasta'),
                'conexion_alta': (r.get('conexion') or ['D'])[0]}
               for r in ramas if r.get('clase') != 'ElmCoup' and r.get('cerrada', True)]
    # Un acoplador cerrado une dos barras en una: las letras pasan sin cambiar.
    entrada += [{'id': r['id'], 'clase': 'ElmCoup', 'desde': r['desde'], 'hasta': r['hasta'], 'n': 3}
                for r in ramas if r.get('clase') == 'ElmCoup' and r.get('cerrada', True)]
    letras, de_rama = letras_de_barras(fases_barra, entrada)
    for r in ramas:
        if str(r['id']) in de_rama:
            r['letras'] = de_rama[str(r['id'])]
    for n, d in nodos.items():
        d['letras'] = letras.get(n) or 'ABC'
        d['carga_fases_mw'], d['carga_fases_mvar'] = {}, {}
    for n, p, q, por_fase, nphase, it2p in cargas:
        d = nodos[n]
        propias = letras_de_carga(d['letras'], int(fases_barra.get(n) or 3), it2p, nphase)
        for letra, (pf, qf) in potencia_por_fase(p, q, propias, por_fase).items():
            d['carga_fases_mw'][letra] = d['carga_fases_mw'].get(letra, 0.0) + pf
            d['carga_fases_mvar'][letra] = d['carga_fases_mvar'].get(letra, 0.0) + qf
    return sum(1 for n in nodos if n not in letras)


def _aproximaciones(ramas: list[dict], comldf: dict) -> list[str]:
    """Lo que la física deja fuera en este grafo (045:RF-3): sin las que el lector ya trae del TechRef (115:RF-7)."""
    aprox = list(APROXIMACIONES)
    for clase, texto in (('ElmLne', SIN_SUSCEPTANCIA), ('ElmTr2', SIN_MAGNETIZACION)):
        de_clase = [r for r in ramas if r['clase'] == clase]
        if de_clase and all('y_desde_s' in r for r in de_clase):
            aprox.remove(texto)
    if comldf.get('iopt_pq'):
        # 115:RF-7 (c): la física del gemelo lleva un exponente común; el modelo de cada tipo lo tiene el motor
        # (``flujo.terminos_de_cargas``), no la muestra del oráculo. Se declara, no se calla.
        aprox.append('dependencia de la tensión de las cargas (iopt_pq): el gemelo usa un exponente común')
    return aprox


def _cargas_de_bt_y_mt(app, raiz: str, nodos: dict, factor: float, medida_p: dict, medida_q: dict) -> list[dict]:
    """115:RF-7 (d): ElmLodlv, ElmLodlvp y ElmLodmv sumadas en su barra o devueltas con el motivo.

    El lector solo recorría ElmLod: la demanda de las cargas de BT y de MT desaparecía del gemelo sin aviso. Se calculan
    como el TechRef con ``flujo.terminos_de_cargas`` a potencia constante (P0 y Q0); lo que no se puede representar
    (una carga de BT sin tipo, un perfil de energía) vuelve con su motivo y bloquea la muestra, como un equipo sin rama.
    """
    ids = list(nodos)
    pos = {n: i for i, n in enumerate(ids)}
    leidas = []
    for clase in CLASES_DE_CARGA[1:]:
        for c in app.GetCalcRelevantObjects(f'*.{clase}') or []:
            if int(getattr(c, 'outserv', 0) or 0):
                continue
            n = _barra(getattr(c, 'bus1', None), raiz)
            d = {'clase': clase, 'id': _id(c, raiz), 'nodo': pos.get(n)}
            d.update({a: v for a in ATRIBUTOS_CARGA_BT_MT if (v := _num(c, a)) is not None})
            if clase == 'ElmLodlvp':
                # La carga de línea cuelga de su tramo: sus dos extremos son los de la línea (LVLoad §2.1, p.2).
                linea = c.GetParent()
                if linea is not None and linea.GetClassName() == 'ElmLne':
                    d['nodo'] = pos.get(_barra(getattr(linea, 'bus1', None), raiz))
                    d['nodo_hasta'] = pos.get(_barra(getattr(linea, 'bus2', None), raiz))
            tipo = getattr(c, 'typ_id', None)
            if tipo is not None:
                d['tipo'] = {a: v for a in ATRIBUTOS_TIPO_BT if (v := _num(tipo, a)) is not None}
            if d['nodo'] is None:
                continue
            leidas.append(d)
            if clase != 'ElmLodlvp':
                medida_p.setdefault(ids[d['nodo']], []).append(_medido(c, 'm:Psum:bus1'))
                medida_q.setdefault(ids[d['nodo']], []).append(_medido(c, 'm:Qsum:bus1'))
    modelo, fuera = terminos_de_cargas(leidas, s_base_mva=1.0, scalelf=factor)
    for nodo, s in zip_estricto(modelo.nodo, modelo.s):
        nodos[ids[int(nodo)]]['carga_p_mw'] += s.real
        nodos[ids[int(nodo)]]['carga_q_mvar'] += s.imag
    return fuera


def resultados(app, proyecto, raiz: str, feeders: list[str]) -> dict:
    """El flujo ya calculado, con unidades, en la forma del episodio (RF-28).

    La usa también ``tools/pide_pf.py`` en cada año del horizonte (RF-53).
    """
    # Una barra a 0 p.u. no tiene subtensión: está en una isla sin fuente. En la copia de
    # IN191–TA295 (2026-10-21) eran 392 de 2470 barras y la mínima salía «0,0 p.u.».
    tensiones, sin_tension, por_fase = {}, [], {}
    for b in app.GetCalcRelevantObjects('*.ElmTerm'):
        if b.HasResults() and (u := _num(b, 'm:u')) is not None:
            ident = identidad_nativa('ElmTerm', clave_pf(b), raiz)
            if u > 0:
                tensiones[ident] = u
                # 082:RF-76: la tensión de cada fase de la barra, en su orden (``m:u:A/B/C``), para la PINN por fases:
                # en el flujo desequilibrado ``m:u`` no es la de su peor fase (082:RF-29). Sin ellas no se escribe nada.
                fases = [_medido(b, f'm:u:{f}') for f in 'ABC']
                if any(x is not None for x in fases):
                    por_fase[ident] = fases
            else:
                sin_tension.append(ident)
    carga = {'lineas': {}, 'transformadores': {}}
    for clase, grupo in (('ElmLne', 'lineas'), ('ElmTr2', 'transformadores')):
        for o in app.GetCalcRelevantObjects(f'*.{clase}'):
            if (pct := _num(o, 'c:loading')) is not None:
                carga[grupo][identidad_nativa(clase, clave_pf(o), raiz)] = pct
    cabeceras, fps, perdidas = {}, {}, 0.0
    elms = {f.loc_name: f for f in proyecto.GetContents('*.ElmFeeder', 1)}
    # Toda la red calculable solo cuando el proyecto es de un alimentador, como ``estudios_pf.medidas``:
    # contar por los del plan sumaba las cargas de todos. En CA191 + PE194 (2026-11-07, lectura de solo
    # CA191) la cabecera era 4 655 kW y las pérdidas −4 690 kW, y la aceptación nativa las rechazaba (044 T4).
    for feeder in feeders:
        elm = elms.get(feeder)
        m = medida(elm, app if len(elms) == 1 else None) if elm is not None else {}
        cabeceras[feeder] = m.get('cabecera_kw')
        kw, kvar = m.get('cabecera_kw'), m.get('cabecera_kvar')
        # El FP de cabecera dice si una caída es de compensación reactiva (RF-50).
        fps[feeder] = (abs(kw) / math.hypot(kw, kvar)
                       if kw is not None and kvar is not None and (kw or kvar) else None)
        if perdidas is not None and m.get('perdidas_kw') is not None:
            perdidas += m['perdidas_kw']
        else:
            perdidas = None
    return {
        'balance': {'unidad': 'kW', 'valores': {'cabeceras': cabeceras}, 'fp_cabeceras': fps},
        'perdidas': ({'unidad': 'kW', 'valores': {'total': perdidas}} if perdidas is not None
                     else {'ausente': 'falta la cabecera o el consumo de algún alimentador'}),
        'cargabilidad': {'unidad': '%', 'valores': carga},
        'tensiones': {'unidad': 'p.u.', 'valores': tensiones, 'sin_tension': sorted(sin_tension),
                      **({'fases': por_fase} if por_fase else {})},
        'confiabilidad': {'ausente': 'la lectura no calcula confiabilidad (spec 012)'},
    }


def resumen_salida(lectura: dict, codigo: int) -> str:
    """La línea del Registro: el código y, si no es 0, su causa (086:RF-125); «código 2» solo no decía por qué."""
    texto = f"Lectura de {lectura.get('project')}: código {codigo}"
    causa = lectura.get('error') or '; '.join(lectura.get('avisos') or [])
    return f'{texto} ({causa})' if codigo and causa else texto


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Lectura de solo lectura de un proyecto de DIgSILENT '
                                            'tras una acción, para el gemelo digital (spec 024)')
    p.add_argument('--plan', required=True)
    p.add_argument('--output-json', required=True)
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    salida = Path(args.output_json)
    accion = (plan.get('native_action_context') or {}).get('action')
    blocked = native_action_block_report(plan, accion or 'digital_twin_snapshot')
    if blocked:
        salida.write_text(json.dumps(blocked, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(blocked['error'])
        return 2
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('digital_twin_snapshot_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        lectura, codigo = ejecutar(app, plan)
    except Exception as exc:  # noqa: BLE001 - la lectura queda siempre escrita (008:RF-17)
        lectura, codigo = {'project': plan.get('project'), 'error': repr(exc),
                           'traza': traceback.format_exc()}, 1
    salida.write_text(json.dumps(lectura, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(resumen_salida({'project': plan.get('project'), **lectura}, codigo))
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

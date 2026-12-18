"""Escaneo de un alimentador en DIgSILENT antes de recalibrar (spec 028).

Reglas sin DIgSILENT: de quién es cada generador, banco y variación que lee
``tools/escanear_alimentador_pf.py``, y qué barra toma la central de un alimentador. Lo propio
del conversor se reconoce solo por sus prefijos (RF-7): en Nasca (2026-10-28) el usuario pone
a mano la central y los bancos de NA295, y la calibración tiene que verlos sin que ningún
nombre de empresa, central o alimentador esté escrito en el código.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..dominio.model import tension_del_banco_en_su_barra, tension_entre_fases_del_banco

#: Prefijos de lo que crea el conversor, con quién lo crea (specs 004, 006, 007, 011, 016, 021, 022).
PREFIJOS_PROPIOS: tuple[tuple[str, str], ...] = (
    ('Central_', 'central de la calibración (021)'),
    ('BC_CAL_', 'banco de la calibración (021:RF-64)'),
    ('Obra_', 'obra (011, 016)'),
    ('Carga_', 'carga nueva (007)'),
    ('Ajuste_', 'ajuste (006)'),
    ('Demandas_', 'demandas (004)'),
    ('Estudio_', 'estudio (011)'),
    ('Transferencia_', 'transferencia (011)'),
    ('REC_', 'tramo reconstruido (022)'),
    ('Fichas_', 'conductores con su ficha (032)'),
    ('SED_NTP_', 'transformadores de SED con su ficha (032)'),
    ('Operacion_', 'equipos del operador puestos en operación (028:RF-50)'),
    ('Reposicion_', 'lo físico repuesto desde el proyecto de origen (101:RF-29)'),
)

#: Variaciones del catálogo (spec 032): activas en «Sin proyecto» y «Con proyecto», nunca en
#: el «Caso base», que conserva los conductores y los kVA del archivo (032:RF-27).
PREFIJOS_CATALOGO: tuple[str, ...] = ('Fichas_', 'SED_NTP_')

#: Clases de generador que se buscan en el alimentador (RF-2).
CLASES_GENERADOR: tuple[str, ...] = ('ElmGenstat', 'ElmSym', 'ElmPvsys', 'ElmAsm')


def vinculantes(variaciones_activas: Iterable[str] | None) -> list[str]:
    """042:RF-136: las variaciones activas en «Con proyecto» que puso el operador, que son las obras vinculantes.

    Como en el PIT (RCD 217-2013, 5.7.2 y 11.4), la red de partida es la real más lo comprometido. El usuario, el
    2026-12-03, decidió que lo comprometido son las obras que el operador puso a mano. Ya están en la red que mide la
    escalera (014:RF-21), así que no se proponen ni se costean de nuevo: solo se listan aparte. Las del conversor
    (obras de corridas anteriores, cargas, ajustes y catálogo) no cuentan.
    """
    return sorted({str(v) for v in variaciones_activas or () if origen_de(str(v))['origen'] == 'operador'})


def origen_de(nombre: str, variacion: str | None = None) -> dict[str, Any]:
    """Quién creó un objeto: el conversor, por su nombre o el de su variación, o el operador
    (RF-3, RF-4, RF-5, RF-7)."""
    for texto in (nombre or '', variacion or ''):
        for prefijo, que in PREFIJOS_PROPIOS:
            if texto.startswith(prefijo):
                return {'origen': 'conversor', 'por': que}
    return {'origen': 'operador', 'por': None}


#: 028:RF-46: veces la corriente de la carga por encima de la cual un regulador está sobredimensionado.
VECES_CORRIENTE_REGULADOR = 5.0
#: 028:RF-46: holgura relativa entre tensiones nominales que se consideran iguales.
HOLGURA_TENSION = 0.05


def revisar_regulador(r: Mapping[str, Any], *, kv_red: float | None, carga_kw: float | None = None) -> list[str]:
    """028:RF-46: lo que no cuadra en un regulador de tensión existente, para decirlo al escanear.

    ``r``: ``regulador``, ``configuracion`` («estrella», «triangulo» u otra), ``ur_unidad_kv`` (tensión nominal de cada
    unidad monofásica), ``ir_a`` (corriente nominal), ``kv_s`` y ``kv_l`` (tensión nominal de sus barras) y
    ``control`` (si regula). LL203 (27-11): el operador puso uno con 22,9 kV por unidad en estrella (debía ser 13,2 kV),
    2 000 A para unos 85 A de carga y el flujo no convergía.
    """
    avisos: list[str] = []
    nombre = str(r.get('regulador') or 'regulador')
    ur, conf = r.get('ur_unidad_kv'), str(r.get('configuracion') or '').lower()
    if kv_red and ur and 'estrella' in conf and abs(ur - kv_red) <= HOLGURA_TENSION * kv_red:
        avisos.append(f'{nombre}: en estrella cada unidad va entre fase y neutro; su tensión nominal debe ser '
                      f'{kv_red / 3 ** 0.5:.2f} kV ({kv_red:g}/√3), no {ur:g} kV: así el flujo no converge.')
    for lado in ('kv_s', 'kv_l'):
        kv = r.get(lado)
        if kv_red and kv is not None and abs(kv - kv_red) > HOLGURA_TENSION * kv_red:
            avisos.append(f"{nombre}: su barra del lado {'S' if lado == 'kv_s' else 'L'} es de {kv:g} kV y la red de "
                          f'{kv_red:g} kV.')
    ir = r.get('ir_a')
    if r.get('control') is not False and carga_kw and carga_kw > 0:
        # 118:RF-87: en DIgSILENT la potencia es positiva cuando entra al equipo por esa barra. Bien puesto, por L sale
        # (Nasca, 2026-12-17: -2,41 MW); el del operador en LL203 la recibía por L y no subía la tensión: 0,719 p.u.
        avisos.append(f'{nombre}: está conectado al revés: la potencia le entra por su lado L, que es el de la carga. '
                      'Intercambie sus dos barras en DIgSILENT; así no regula la tensión aguas abajo.')
    if ir and kv_red and carga_kw:
        i_carga = abs(carga_kw) / (3 ** 0.5 * kv_red)
        if ir > VECES_CORRIENTE_REGULADOR * i_carga:
            avisos.append(f'{nombre}: {ir:,.0f} A nominales para unos {i_carga:,.0f} A de carga: está sobredimensionado.')
    if r.get('control') is False:
        avisos.append(f'{nombre}: tiene el control de tomas desactivado: no regula.')
    return avisos


def resumen(escaneo: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """Cuántos generadores, bancos y cargas cambiadas tiene cada alimentador, y de quién."""
    out = {}
    for a, d in (escaneo.get('alimentadores') or {}).items():
        gens = d.get('generadores') or []
        bancos = d.get('bancos') or []
        out[a] = {'generadores': len(gens),
                  'generadores_del_operador': sum(g.get('origen') == 'operador' for g in gens),
                  'bancos': len(bancos),
                  'bancos_del_operador': sum(b.get('origen') == 'operador' for b in bancos),
                  'bancos_de_calibracion': sum(b.get('origen') == 'conversor' for b in bancos),
                  'cargas_cambiadas': len(d.get('cargas_cambiadas') or []),
                  # 028:RF-62 (Nasca, 2026-12-12): los del conversor (la conexión de su central y los cortes de la
                  # variación de fichas, 032) no son del operador: «LL203: 1 tramo nuevo» y «NA205: 3 tramos nuevos»
                  # salían sin que el TXT de octubre trajera ningún incremento frente a DIgSILENT.
                  'tramos_nuevos': sum(t.get('origen') != 'conversor' for t in d.get('tramos_nuevos') or []),
                  'tramos_nuevos_del_conversor': sum(t.get('origen') == 'conversor'
                                                     for t in d.get('tramos_nuevos') or []),
                  'tramos_cambiados': len(d.get('tramos_cambiados') or []),           # RF-26
                  'reguladores': len(d.get('reguladores') or [])}                       # RF-46
    return out


def nodo_de_central(escaneo: Mapping[str, Any] | None, alimentador: str) -> str | None:
    """La barra de la central de ``alimentador`` según el escaneo (RF-11, RF-12, RF-15).

    La del generador en servicio que puso el operador y, si no hay, la del que creó la
    calibración. Con dos o más barras distintas del mismo origen no se elige: lo decide el
    operador.
    """
    d = ((escaneo or {}).get('alimentadores') or {}).get(alimentador) or {}
    gens = [g for g in d.get('generadores') or [] if g.get('en_servicio') and g.get('barra')]
    for origen in ('operador', 'conversor'):
        barras = sorted({str(g['barra']) for g in gens if g.get('origen') == origen})
        if len(barras) == 1:
            return barras[0]
        if barras:
            return None
    return None




#: 028:RF-45: qué se compara de cada clase entre el «Caso base» y «Sin proyecto», y bajo qué lista sale.
CLASES_FRENTE_AL_BASE = {'ElmLne': 'tramo', 'ElmLod': 'carga', 'ElmLodlv': 'carga', 'ElmShnt': 'banco',
                         'ElmCoup': 'maniobra', 'StaSwitch': 'maniobra', 'ElmTr2': 'sed'}
#: 028:RF-45 (usuario, 26-11): de un tramo solo cuentan las obras, otro conductor (la sección) o más ternas; la longitud y
#: los parámetros de su ficha no («solo cuando se haya incrementado nueva terna o cambiado de sección de cable»).
CAMBIOS_DE_OBRA_EN_TRAMOS = ('tipo', 'ternas')


def diferencias_frente_al_base(base: Mapping[tuple[str, str], Mapping[str, Any]],
                               sin: Mapping[tuple[str, str], Mapping[str, Any]]) -> dict[str, list]:
    """028:RF-45 — lo que cambió en «Sin proyecto» respecto del «Caso base», donde el operador no tocó nada.

    ``base`` y ``sin`` son la foto de un alimentador en cada caso: ``(clase, nombre) → atributos``. Salen los tramos y
    bancos nuevos, los tramos quitados y lo cambiado de tramos, cargas, bancos y maniobras con su antes y su después;
    lo igual no sale. El 26-11 el operador cambió en «Sin proyecto» de PA217 tramos, cargas, bancos y maniobras y el
    escaneo decía «ninguno»: solo comparaba con el DGS, las variaciones del operador y la última calibración.
    """
    out: dict[str, list] = {k: [] for k in ('tramos_nuevos', 'tramos_cambiados', 'tramos_quitados', 'cargas_cambiadas',
                                            'bancos_nuevos', 'bancos_cambiados', 'maniobras_cambiadas', 'sed_nuevas',
                                            'sed_cambiadas')}
    for clave in sorted(set(base) | set(sin)):
        clase, nombre = clave
        que = CLASES_FRENTE_AL_BASE.get(clase)
        if que is None:
            continue
        antes, despues = base.get(clave), sin.get(clave)
        if antes is None:
            if que in ('tramo', 'banco'):
                out[f'{que}s_nuevos'].append({que: nombre, **dict(despues or {})})
            elif que == 'sed':
                out['sed_nuevas'].append({'sed': nombre, **dict(despues or {})})
            continue
        if despues is None:
            if que == 'tramo':
                out['tramos_quitados'].append({'tramo': nombre, **dict(antes)})
            continue
        cambios = {k: (antes.get(k), despues.get(k)) for k in sorted(set(antes) | set(despues))
                   if k not in ('desde', 'hasta') and antes.get(k) != despues.get(k)
                   and (que != 'tramo' or k in CAMBIOS_DE_OBRA_EN_TRAMOS)}
        if cambios:
            lista = {'tramo': 'tramos_cambiados', 'carga': 'cargas_cambiadas', 'banco': 'bancos_cambiados',
                     'maniobra': 'maniobras_cambiadas', 'sed': 'sed_cambiadas'}[que]
            out[lista].append({que: nombre, 'cambios': cambios})
    return out


#: Sufijo con que la variación de fichas del conversor (032) nombra el tipo de cada conductor.
SUFIJO_FICHA = '_FICHA'


def solo_su_ficha(cambios: Mapping[str, Any]) -> bool:
    """028:RF-48: el cambio de un tramo es solo el de la variación de fichas del conversor (032): su tipo pasa a su propia
    ficha («AA05003D → AA05003D_FICHA») y nada más. Otro calibre, más cables en paralelo, otro largo o el servicio son
    del operador aunque los grabe esa variación: en PA217 (Pisco, 2026-12-02) los 2 cables en paralelo de 26 tramos de
    la troncal se grabaron en «Fichas_» y el escaneo no los veía."""
    if set(cambios) != {'tipo'}:
        return False
    antes, despues = (str(x or '') for x in cambios['tipo'])
    return despues.endswith(SUFIJO_FICHA) and despues[:-len(SUFIJO_FICHA)] == antes


def cambios_del_operador(escaneo: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """028:RF-49: lo que el operador cambió en «Sin proyecto», del escaneo de un proyecto, para llevarlo al mismo nodo y
    al mismo tramo de otro proyecto de la misma red (una reconversión con un archivo más nuevo).

    Bancos de origen operador (no los de la calibración, que la calibración vuelve a poner) y tramos cambiados frente al
    «Caso base» con lo que tienen ahora: tipo, cables en paralelo, largo y servicio. Lo que no se traslada solo
    (generadores, reguladores, tramos nuevos o quitados) se dice en ``sin_trasladar`` para hacerlo a mano.
    """
    out: dict[str, list[dict[str, Any]]] = {'bancos': [], 'tramos': [], 'sin_trasladar': []}
    for f, a in sorted((escaneo.get('alimentadores') or {}).items()):
        for b in list(a.get('bancos') or []) + list(a.get('bancos_en_barra') or []):
            if b.get('origen') == 'operador':
                out['bancos'].append({'alimentador': f, **{k: b.get(k) for k in (
                    'banco', 'barra', 'kv', 'q_nominal_kvar', 'escalones', 'en_servicio')}})
        for t in a.get('tramos_cambiados') or []:
            cambios = t.get('cambios') or {}
            if cambios and solo_su_ficha(cambios):
                continue
            nuevo = ({k: v[1] for k, v in cambios.items()} if cambios else
                     {k: t.get(k) for k in ('tipo', 'km', 'en_servicio', 'ternas') if t.get(k) is not None})
            out['tramos'].append({'alimentador': f, 'tramo': t.get('tramo'), **nuevo})
        for clave, que in (('generadores', 'generador'), ('reguladores', 'regulador'), ('tramos_nuevos', 'tramo nuevo')):
            for x in a.get(clave) or []:
                if x.get('origen', 'operador') == 'operador':
                    out['sin_trasladar'].append({'alimentador': f, 'que': que,
                                                 'nombre': x.get('generador') or x.get('regulador') or x.get('tramo')})
        for t in (a.get('frente_al_caso_base') or {}).get('tramos_quitados') or []:
            out['sin_trasladar'].append({'alimentador': f, 'que': 'tramo quitado', 'nombre': t.get('tramo')})
    return out


#: 028:RF-50: prefijo de la variación del conversor que pone en operación los equipos del operador.
PREFIJO_OPERACION = 'Operacion_'


def revisar_operacion(equipo: Mapping[str, Any]) -> dict[str, list]:
    """028:RF-50: lo que le falta a un equipo del operador para estar en operación, y cómo se corrige.

    ``equipo``: ``clase`` (de DIgSILENT), ``nombre``, ``en_servicio``, ``conectado`` (todos sus lados con barra),
    ``barras_en_servicio``, ``interruptores_cerrados``, ``energizado`` (con tensión tras el flujo; ``None`` sin flujo) y,
    según la clase, ``pasos_activos``, ``pasos_max`` y ``q_paso_kvar`` (banco) o ``control`` (regulador). Lo que no se
    sabe (``None``) no se corrige. Devuelve ``correcciones`` (``(qué, valor, motivo)``: ``outserv``, ``ncapa``,
    ``ntrcn``, ``interruptores`` o ``barras``) y ``sin_arreglo`` (motivos que piden resolverlo a mano).
    """
    nombre = str(equipo.get('nombre') or equipo.get('clase') or 'equipo')
    correcciones: list[tuple[str, Any, str]] = []
    sin_arreglo: list[str] = []
    if equipo.get('conectado') is False:
        sin_arreglo.append(f'{nombre}: no está unido a una barra en todos sus lados; indique su barra en DIgSILENT.')
    if equipo.get('en_servicio') is False:
        correcciones.append(('outserv', 0, f'{nombre}: estaba fuera de servicio; se pone en servicio.'))
    if equipo.get('barras_en_servicio') is False:
        correcciones.append(('barras', 0, f'{nombre}: su barra estaba fuera de servicio; se pone en servicio.'))
    if equipo.get('interruptores_cerrados') is False:
        correcciones.append(('interruptores', 1, f'{nombre}: el interruptor de su celda estaba abierto; se cierra.'))
    if equipo.get('clase') == 'ElmShnt':
        q, maximo = equipo.get('q_paso_kvar'), equipo.get('pasos_max')
        if q is not None and q <= 0:
            sin_arreglo.append(f'{nombre}: su escalón no tiene potencia ({q} kvar); indíquela en DIgSILENT.')
        elif equipo.get('pasos_activos') == 0 and maximo:
            correcciones.append(('ncapa', int(maximo), f'{nombre}: no tenía ningún escalón en servicio; se ponen '
                                                         f'los {int(maximo)}.'))
        # 028:RF-58: DIgSILENT toma ``ushnm`` como tensión de línea (Bcap = Qcap/ushnm²). EBCPA1_1 de PA111 (Pisco,
        # 2026-12-07), puesto a mano con los 6 kV de sus unidades en estrella en una barra de 10 kV, entregaba
        # (10/6)² = 2,8 veces sus 960 kvar: la cabecera salía capacitiva (−2 508 kvar) y 70 barras sobre 1,06 p.u.
        # 028:RF-64: el banco va a la tensión nominal de su barra, no a 6·√3 = 10,39 kV (EBCIN114 de Ica, 2026-12-12:
        # en su barra de 10 kV daba el 93 % de sus 450 kvar); y uno ya puesto a otra tensión también vuelve a la barra.
        ushnm, barra_kv = equipo.get('ushnm_kv'), equipo.get('barra_kv')
        if tension_entre_fases_del_banco(ushnm, barra_kv) is not None:
            correcciones.append(('ushnm', round(float(barra_kv), 4), (
                f'{nombre}: su tensión nominal ({ushnm:g} kV) es la fase-neutro de sus unidades en una barra de '
                f'{barra_kv:g} kV y entregaba {(barra_kv / ushnm) ** 2:.1f} veces sus kvar; se pone la de su barra, '
                f'{barra_kv:g} kV.')))
        elif tension_del_banco_en_su_barra(ushnm, barra_kv) is not None:
            correcciones.append(('ushnm', round(float(barra_kv), 4), (
                f'{nombre}: su tensión nominal ({ushnm:g} kV) no es la de su barra y entregaba '
                f'{(barra_kv / ushnm) ** 2:.2f} veces sus kvar; se pone la de su barra, {barra_kv:g} kV.')))
    if equipo.get('clase') == 'ElmVoltreg' and equipo.get('control') is False:
        correcciones.append(('ntrcn', 1, f'{nombre}: tenía el control de tomas desactivado; se activa.'))
    if equipo.get('energizado') is False and not correcciones and equipo.get('conectado') is not False:
        sin_arreglo.append(f'{nombre}: está en servicio pero sin tensión: su red no llega a ninguna fuente.')
    return {'correcciones': correcciones, 'sin_arreglo': sin_arreglo}

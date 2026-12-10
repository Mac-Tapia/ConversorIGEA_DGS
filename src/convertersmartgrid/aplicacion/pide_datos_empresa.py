"""Los datos de la empresa que el PIDE pide, sacados de las fuentes que el conversor ya lee (072:RF-165 a RF-167).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 7.2, 7.3, 8.3,
10 b) y c) y 12.4 a). Hasta el 08-12 el análisis del mercado (usuarios, ventas por sector y opción tarifaria, ingreso a
BT, grandes consumidores), el estado y la antigüedad de las instalaciones y las instalaciones nuevas para habilitaciones
urbanas quedaban «en falta» porque ninguna fuente los traía con ese nombre. Los trae la red cargada: cada suministro del
CARGA (y de la .mdb o del expediente VNR-GIS, que el conversor lleva al mismo modelo) con su tipo de cliente, su energía,
su número de clientes, su potencia y su año de alta, y cada SED con su potencia.

Lo que la fuente no da se deduce con una regla escrita y se anota como deducido, con la regla (memoria «Reconstruir, no
bloquear»): nunca se presenta como dato de la empresa. Lo que ni se lee ni se deduce queda vacío con su motivo, nunca en
cero. Puro: quien llama le pasa las cargas y las SED ya leídas.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .pide_mercado import sector as _sector

#: Cuántas veces al año factura el periodo de la energía de cada suministro de la fuente. Sin el periodo declarado en
#: el perfil (``planificacion.periodo_energia_cargas``) la energía no se anualiza: los repartos por sector y por nivel
#: son proporciones y valen igual, pero un MW.h anual supuesto se confundiría con uno facturado.
VECES_POR_ANIO = {'mensual': 12, 'bimestral': 6, 'trimestral': 4, 'semestral': 2, 'anual': 1}
SIN_PERIODO = ('el perfil no declara el periodo de la energía de las cargas («planificacion.periodo_energia_cargas»: '
               'mensual o anual): las ventas en MW.h al año no se calculan; los repartos sí')
#: Opción tarifaria del pliego (MT2…MT4, BT2…BT8 con su letra): si el tipo de cliente de la fuente la trae, es la opción.
_OPCION = re.compile(r'^(MT[2-4]|BT[2-8][A-Z]?)$')
REGLA_NIVEL = ('una carga con SED de distribución se vende en baja tensión y una sin SED, en media: así lo modela el '
               'conversor desde la fuente')
REGLA_GRAN_CONSUMIDOR = ('gran consumidor: el suministro en media tensión o el que llega al umbral del perfil '
                         '(«planificacion.umbral_gran_consumidor_mw»)')
REGLA_USUARIOS = ('usuarios de cada año: los de alta hasta ese año en la fuente; las bajas no las trae, así que la '
                  'serie es la de los que siguen hoy')
REGLA_ANTIGUEDAD = ('año de instalación de la SED: el alta más antigua de los suministros que atiende (una instalación '
                    'existe al menos desde el primer suministro que alimenta); de un alimentador, el de su SED más antigua')
REGLA_ESTADO = ('estado por la edad frente a la vida útil del perfil (art. 8.3): hasta la mitad, bueno; hasta la vida '
                'útil, regular; pasada, malo')
REGLA_HABILITACION = ('usuarios nuevos de cada año: los de hoy por el crecimiento anual de sus altas de los últimos años; '
                      'cada uno con la potencia y los kVA de SED por usuario de su alimentador hoy')


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _anio(x: Any) -> int | None:
    v = _num(x)
    return int(v) if v is not None and 1900 <= v <= 2200 else None


# ------------------------------------------------------------------ 072:RF-165: mercado (10.b.04 y 10.c.02)
def cargas_de_modelo(modelo: Any, *, sistema: str | None = None) -> list[dict[str, Any]]:
    """Las cargas de un ``FeederModel`` como las lee este módulo: alimentador, sistema, SED, tipo, energía, clientes,
    kW, kVA y año de alta."""
    out = []
    for c in getattr(modelo, 'loads', ()) or ():
        out.append({'alimentador': getattr(c, 'feeder', '') or getattr(modelo, 'feeder_id', ''), 'sistema': sistema,
                    'suministro': getattr(c, 'customer_number', '') or getattr(c, 'device_number', ''),
                    'sed': getattr(c, 'sed_code', '') or '', 'tipo': getattr(c, 'customer_type', '') or '',
                    'kwh': _num(getattr(c, 'kwh', None)), 'usuarios': int(getattr(c, 'customers', 0) or 0),
                    'kw': (_num(getattr(c, 'p_mw', None)) or 0.0) * 1000.0,
                    'kva': _num(getattr(c, 'connected_kva', None)), 'anio_alta': _anio(getattr(c, 'year', None))})
    return out


def _clase(tipo: str) -> tuple[str | None, str | None]:
    """(sector de consumo, opción tarifaria) del tipo de cliente de la fuente; lo que no reconoce, ``None``."""
    t = str(tipo or '').strip().upper().replace(' ', '')
    if _OPCION.match(t):
        return None, t
    return _sector(tipo), None


def mercado_de_la_red(cargas: Iterable[Mapping[str, Any]], *, anio_base: int, periodo_energia: str | None = None,
                      umbral_gran_consumidor_mw: float | None = None,
                      cabeceras_kw: Mapping[str, float | None] | None = None,
                      perdidas_kw: Mapping[str, float | None] | None = None) -> dict[str, Any]:
    """072:RF-165: el análisis del mercado del art. 7.3 con la red cargada: usuarios y ventas por sector de consumo y por
    opción tarifaria, el ingreso a baja tensión, los grandes consumidores, los usuarios de cada año por su año de alta
    con su tasa, el factor de carga de las ventas sobre la máxima de cabecera y las pérdidas de potencia en la máxima.

    ``cabeceras_kw`` y ``perdidas_kw`` son las del diagnóstico del año 00 en DIgSILENT, por alimentador. Cada valor
    deducido lleva su regla en ``deducidos``; lo que falta, su motivo en ``motivos``."""
    veces = VECES_POR_ANIO.get(str(periodo_energia or '').strip().lower())
    motivos: list[str] = [] if veces else [SIN_PERIODO]
    deducidos = [{'campo': 'nivel de tensión de la venta', 'regla': REGLA_NIVEL},
                 {'campo': 'gran consumidor', 'regla': REGLA_GRAN_CONSUMIDOR},
                 {'campo': 'usuarios por año', 'regla': REGLA_USUARIOS}]
    por_sector: dict[str, dict[str, float]] = defaultdict(lambda: {'usuarios': 0, 'energia': 0.0, 'suministros': 0})
    por_opcion: dict[str, dict[str, float]] = defaultdict(lambda: {'usuarios': 0, 'energia': 0.0, 'suministros': 0})
    por_nivel = {'MT': {'usuarios': 0, 'energia': 0.0}, 'BT': {'usuarios': 0, 'energia': 0.0}}
    altas: dict[int, int] = defaultdict(int)
    sin_alta = sin_energia = 0
    grandes, registros = [], []
    lista = list(cargas)
    for c in lista:
        sector, opcion = _clase(c.get('tipo'))
        nivel = 'BT' if c.get('sed') else 'MT'
        usuarios = int(c.get('usuarios') or 0)
        energia = _num(c.get('kwh'))
        if energia is None:
            sin_energia += 1
        for grupo, clave in ((por_sector, sector or 'sin sector reconocido'), (por_opcion, opcion or 'sin opción')):
            g = grupo[clave]
            g['usuarios'] += usuarios
            g['energia'] += energia or 0.0
            g['suministros'] += 1
        por_nivel[nivel]['usuarios'] += usuarios
        por_nivel[nivel]['energia'] += energia or 0.0
        alta = _anio(c.get('anio_alta'))
        if alta is None:
            sin_alta += 1
        else:
            altas[alta] += max(usuarios, 1)
        kw = _num(c.get('kw'))
        if nivel == 'MT' or (umbral_gran_consumidor_mw is not None and kw is not None
                             and kw / 1000.0 >= float(umbral_gran_consumidor_mw)):
            grandes.append({'suministro': c.get('suministro'), 'alimentador': c.get('alimentador'),
                            'sistema': c.get('sistema'), 'nivel': nivel, 'kw': kw,
                            'energia_mwh_anio': energia * veces / 1000.0 if veces and energia is not None else None})
        # Los registros con la forma de ``pide_mercado`` (art. 7.2, nivel «suministro») para su análisis por segmento.
        registros.append({'nivel': 'suministro', 'codigo': c.get('suministro'), 'sistema': c.get('sistema'),
                          'anio': anio_base, 'sector': sector, 'mercado': None, 'tension': nivel,
                          'energia_mwh': energia * veces / 1000.0 if veces and energia is not None else None,
                          'demanda_mw': kw / 1000.0 if kw is not None else None})
    total_energia = sum(g['energia'] for g in por_nivel.values())

    def resumen(grupo):
        return {k: {'usuarios': int(v['usuarios']), 'suministros': int(v['suministros']),
                    'ventas_mwh_anio': v['energia'] * veces / 1000.0 if veces else None,
                    'participacion_pct': 100.0 * v['energia'] / total_energia if total_energia else None}
                for k, v in sorted(grupo.items())}
    if sin_energia:
        motivos.append(f'{sin_energia} suministros sin energía en la fuente: no pesan en las ventas')
    if sin_alta:
        motivos.append(f'{sin_alta} suministros sin año de alta: no entran en la serie de usuarios')
    # Usuarios de cada uno de los diez años del art. 7.2 por su año de alta, y su tasa media compuesta.
    anios = list(range(anio_base - 9, anio_base + 1))
    serie = {a: sum(n for alta, n in altas.items() if alta <= a) for a in anios}
    con = [(a, n) for a, n in serie.items() if n > 0]
    tasa = ((con[-1][1] / con[0][1]) ** (1.0 / (con[-1][0] - con[0][0])) - 1.0
            if len(con) >= 2 and con[-1][0] > con[0][0] else None)
    if tasa is None:
        motivos.append('sin dos años con usuarios de alta: no hay tasa de crecimiento de usuarios')
    ventas_bt = por_nivel['BT']['energia'] * veces / 1000.0 if veces else None
    fc, perdidas = {}, {}
    for alim, kw_cab in sorted((cabeceras_kw or {}).items()):
        kw_cab = _num(kw_cab)
        e = sum((_num(c.get('kwh')) or 0.0) for c in lista if c.get('alimentador') == alim)
        fc[alim] = (e * veces / (kw_cab * 8760.0) if veces and kw_cab and e else None)
        p = _num((perdidas_kw or {}).get(alim))
        perdidas[alim] = 100.0 * p / kw_cab if p is not None and kw_cab else None
    if cabeceras_kw:
        deducidos.append({'campo': 'factor de carga', 'regla': 'ventas del año sobre la máxima de cabecera del '
                                                               'diagnóstico por 8 760 h (fc de las ventas)'})
    return {'anio_base': anio_base, 'suministros': len(lista),
            'usuarios': sum(int(c.get('usuarios') or 0) for c in lista),
            'por_sector': resumen(por_sector), 'por_opcion_tarifaria': resumen(por_opcion),
            'por_nivel': {n: {'usuarios': int(v['usuarios']),
                              'ventas_mwh_anio': v['energia'] * veces / 1000.0 if veces else None,
                              'participacion_pct': 100.0 * v['energia'] / total_energia if total_energia else None}
                          for n, v in por_nivel.items()},
            'ingreso_bt_mwh_anio': ventas_bt,
            'grandes_consumidores': sorted(grandes, key=lambda g: -(g['kw'] or 0.0)),
            'usuarios_por_anio': serie, 'tasa_usuarios': tasa,
            'factor_carga': fc, 'perdidas_potencia_pct': perdidas,
            'registros': registros, 'deducidos': deducidos, 'motivos': motivos}


# ------------------------------------------------------------------ 072:RF-166: estado y antigüedad (10.b.09)
def estado_por_edad(edad: float | None, vida_util: float | None) -> str | None:
    """El estado de conservación deducido de la edad frente a la vida útil (``REGLA_ESTADO``)."""
    if edad is None or not vida_util:
        return None
    r = edad / float(vida_util)
    return 'bueno' if r <= 0.5 else 'regular' if r <= 1.0 else 'malo'


def instalaciones_de_la_red(seds: Iterable[Mapping[str, Any]], cargas: Iterable[Mapping[str, Any]], *,
                            anio_00: int | None, vida_util_anios: float | None,
                            de_la_fuente: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """072:RF-166: el año de instalación y el estado de cada SED y de cada alimentador (art. 8.3).

    Manda lo que traiga la fuente (``de_la_fuente``: por código, ``anio_instalacion`` y ``estado``, del expediente
    VNR-GIS o de la .mdb). Lo demás se deduce con ``REGLA_ANTIGUEDAD`` y ``REGLA_ESTADO`` y va marcado ``deducido``.
    Una SED sin suministros con alta, sin dato de la fuente, queda sin año con su motivo."""
    fuente = de_la_fuente or {}
    alta_de_sed: dict[str, int] = {}
    for c in cargas:
        a, sed = _anio(c.get('anio_alta')), str(c.get('sed') or '')
        if a is not None and sed:
            alta_de_sed[sed] = min(a, alta_de_sed.get(sed, a))
    filas, motivos = [], []
    if anio_00 is None:
        motivos.append('sin el año 00 del estudio no se calcula la edad ni el estado')
    if not vida_util_anios:
        motivos.append('el perfil no da la vida útil («planificacion.vida_util_anios»): el estado no se deduce')
    por_alim: dict[str, list[dict]] = defaultdict(list)
    for s in seds:
        codigo = str(s.get('sed') or s.get('codigo') or '')
        f = fuente.get(codigo) or {}
        anio = _anio(f.get('anio_instalacion'))
        origen_anio = 'fuente' if anio is not None else None
        if anio is None and codigo in alta_de_sed:
            anio, origen_anio = alta_de_sed[codigo], 'deducido'
        edad = anio_00 - anio if anio is not None and anio_00 is not None else None
        estado = str(f.get('estado')).strip().lower() if f.get('estado') else None
        origen_estado = 'fuente' if estado else None
        if estado is None and (e := estado_por_edad(edad, vida_util_anios)) is not None:
            estado, origen_estado = e, 'deducido'
        fila = {'clase': 'sed', 'codigo': codigo, 'alimentador': s.get('alimentador'), 'sistema': s.get('sistema'),
                'kva': _num(s.get('kva')), 'anio_instalacion': anio, 'origen_anio': origen_anio, 'edad': edad,
                'estado': estado, 'origen_estado': origen_estado,
                'motivo': None if anio is not None else 'ni la fuente ni sus suministros dan el año de instalación'}
        filas.append(fila)
        por_alim[str(s.get('alimentador') or '')].append(fila)
    for alim, lista in sorted(por_alim.items()):
        con = [f for f in lista if f['anio_instalacion'] is not None]
        anio = min((f['anio_instalacion'] for f in con), default=None)
        edad = anio_00 - anio if anio is not None and anio_00 is not None else None
        filas.append({'clase': 'alimentador', 'codigo': alim, 'alimentador': alim, 'sistema': lista[0].get('sistema'),
                      'kva': None, 'anio_instalacion': anio, 'origen_anio': 'deducido' if anio is not None else None,
                      'edad': edad, 'estado': estado_por_edad(edad, vida_util_anios),
                      'origen_estado': 'deducido' if estado_por_edad(edad, vida_util_anios) else None,
                      'motivo': None if anio is not None else 'ninguna de sus SED tiene año de instalación'})
    deducidas = sum(1 for f in filas if 'deducido' in (f['origen_anio'], f['origen_estado']))
    resumen: dict[str, dict[str, int]] = defaultdict(lambda: {'bueno': 0, 'regular': 0, 'malo': 0, 'sin_dato': 0})
    for f in filas:
        if f['clase'] == 'sed':
            resumen[str(f.get('sistema') or 'sin sistema')][f['estado'] if f['estado'] in ('bueno', 'regular', 'malo')
                                                             else 'sin_dato'] += 1
    return {'instalaciones': filas, 'resumen_por_sistema': {k: dict(v) for k, v in sorted(resumen.items())},
            'deducidas': deducidas, 'de_la_fuente': sum(1 for f in filas if 'fuente' in (f['origen_anio'],
                                                                                        f['origen_estado'])),
            'reglas': [REGLA_ANTIGUEDAD, REGLA_ESTADO], 'motivos': motivos}


# ------------------------------------------------------------------ 072:RF-167: habilitaciones urbanas (12.4.a)
def habilitaciones_urbanas(cargas: Iterable[Mapping[str, Any]], seds: Iterable[Mapping[str, Any]], *,
                           anio_base: int, anios_pide: Sequence[int],
                           anios_tasa: int = 5) -> tuple[list[dict[str, Any]], list[str]]:
    """072:RF-167: las instalaciones nuevas para las habilitaciones urbanas y los usuarios aún no atendidos de cada
    alimentador (art. 12.4 a), como alternativas «nueva_sed» del rubro de ampliación, una por alimentador y año del PIDE.

    Los usuarios nuevos salen del crecimiento de las altas de baja tensión de los últimos ``anios_tasa`` años; su
    potencia y sus kVA de SED, de los de su alimentador hoy por usuario (``REGLA_HABILITACION``). Todo va marcado como
    deducido; un alimentador sin dos años de altas o sin potencia por usuario no da alternativa y se dice."""
    por_alim: dict[str, dict[str, Any]] = defaultdict(lambda: {'altas': defaultdict(int), 'usuarios': 0, 'kw': 0.0,
                                                               'sistema': None})
    for c in cargas:
        if not c.get('sed'):
            continue                    # los de media no son habilitaciones urbanas: van como cargas nuevas (030:RF-9)
        a = por_alim[str(c.get('alimentador') or '')]
        a['usuarios'] += int(c.get('usuarios') or 0)
        a['kw'] += _num(c.get('kw')) or 0.0
        a['sistema'] = a['sistema'] or c.get('sistema')
        if (alta := _anio(c.get('anio_alta'))) is not None:
            a['altas'][alta] += max(int(c.get('usuarios') or 0), 1)
    kva: dict[str, float] = defaultdict(float)
    for s in seds:
        kva[str(s.get('alimentador') or '')] += _num(s.get('kva')) or 0.0
    alternativas, avisos = [], []
    desde = anio_base - anios_tasa
    for alim, a in sorted(por_alim.items()):
        antes = sum(n for alta, n in a['altas'].items() if alta <= desde)
        hoy = sum(n for alta, n in a['altas'].items() if alta <= anio_base)
        if antes <= 0 or hoy <= antes or not a['usuarios']:
            avisos.append(f'{alim}: sin crecimiento de altas de baja tensión en los últimos {anios_tasa} años: no se '
                          'formulan habilitaciones urbanas')
            continue
        tasa = (hoy / antes) ** (1.0 / anios_tasa) - 1.0
        kw_u, kva_u = a['kw'] / a['usuarios'], (kva[alim] / a['usuarios'] if kva[alim] else None)
        for t in sorted(int(x) for x in anios_pide):
            nuevos = a['usuarios'] * ((1 + tasa) ** t - (1 + tasa) ** (t - 1))
            if nuevos < 1:
                continue
            n = int(round(nuevos))
            alternativas.append({
                'alternativa': 'nueva_sed', 'rubro': 'ampliacion_reforzamiento', 'caracter': 'general',
                'alimentador': alim, 'sistema': a['sistema'], 'elemento': f'habilitación urbana {alim} año {t:02d}',
                'causa': 'usuarios_nuevos', 'anio': t, 'usuarios': n, 'kw_nuevos': n * kw_u,
                'kva_sed': n * kva_u if kva_u is not None else None, 'km_bt': None, 'km': None,
                'problemas': [f'{n} usuarios nuevos en el año {t:02d} (tasa de altas {tasa:.2%})'],
                'deducido': True, 'motivo': f'deducido: {REGLA_HABILITACION}',
                'motivo_sin_obra': 'la SED nueva se ubica con el diseño de la habilitación: queda propuesta para el '
                                   'operador'})
    return alternativas, avisos

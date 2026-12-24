#!/usr/bin/env python
"""Guion de DIgSILENT del PIT: exporta la red de transmisión del área y la estudia por año (spec 107, T12).

Corre con el intérprete de PowerFactory, en el carril ``powerfactory`` (P7), y sobre una **copia** del proyecto de
transmisión: nunca sobre el del operador.

* ``--exportar-red``: las barras, la red externa, las líneas, los transformadores de dos y tres devanados y la
  compensación del proyecto activo, en el contrato ``RedArea`` del PIT (``pit/red_area.py``). Lo que DIgSILENT no da
  (un tipo sin asignar, un atributo vacío) no se rellena: el elemento sale sin ese dato y el PIT lo lista en
  ``faltantes`` (107:RF-4). La red externa y la compensación salen con la tensión nominal de su barra, y la red
  externa con su tipo de barra (``bustp``), que dice cuál es la referencia del flujo (107:RF-3).
* Cada elemento lleva un ``id`` único, su ruta desde la red (``<red>.ElmNet/<subestación>.ElmSubstat/<barra>.ElmTerm``),
  y su ``nombre`` aparte: en un proyecto de transmisión las barras de cada subestación se llaman «1», «2», «3»… y el
  nombre solo uniría barras distintas. Las tensiones, las cargabilidades y el estado del estudio usan las mismas claves,
  y así los resultados de DIgSILENT y del motor abierto se emparejan por ``id`` (107:RF-25).
* Los acoplamientos (``ElmCoup``) salen como uniones de barras con su estado (``cerrado``): una barra partida por un
  acoplamiento cerrado es una sola en el flujo (107:RF-25).
* Los condensadores y las reactancias serie (``ElmScap``, ``ElmSind``) salen como ramas ``serie`` con su R y su X en
  ohmios; sin ellos una red de transmisión con compensación serie queda partida (107:RF-26).
* La máquina que DIgSILENT declara de referencia (``ip_ctrl``) sale como red externa de referencia (SL) con su
  consigna de tensión, y la red externa con su consigna de potencia (``pgini``, ``qgini``): un proyecto cuya
  referencia es una máquina y cuyas redes externas son PQ se puede calcular con el motor abierto (107:RF-25).
* Sin esa opción, por cada año del plan (``anios``: año → caso de estudio): ``ComLdf``, ``ComSimoutage`` y ``ComRel3``,
  los que pida el plan en ``estudios``. Antes y después se lee el estado del caso (demanda de las cargas, variaciones,
  hora de estudio y etapa que graba) y ``estudios_red_pf.cambios_de_estado`` comprueba que no quedó nada cambiado.

* Con ``por_anios`` en el plan (107 T64, ``por_anio.plan_digsilent_por_anios``): cada año del estudio en «PIT/Año NN»,
  en casos y en escenarios, con «Sin proyecto», «Cargas nuevas» y «Con proyecto»; este último con las variaciones de
  las obras heredadas hasta ese año, como ``tools/pide_pf.py`` con ``corto_plazo``.

* El PIT sobre el ``.pfd`` de un periodo (107:RF-161 a RF-176, ``pit/obras_pfd.plan_del_guion``): con
  ``listar_carpeta``, los modelos ya importados de la carpeta del PIT con su huella; con ``copiar_de``, una copia de
  trabajo del modelo (nunca el modelo); con ``obras_pfd``, cada obra como variación y etapa con su fecha de activación
  y sus altas y bajas grabadas, después cada año en «PIT/Año NN» con su hora, sus obras y la demanda del F-121 en su
  escenario, y con ``exportar_pfd``, el ``.pfd`` resultante (``ComPfdexport``).

    python tools/pit_pf.py --plan plan.json --output-json informe.json [--exportar-red]

El plan lleva ``project``, ``folder``, ``area`` y ``titular`` (los que asigna el perfil al proyecto exportado), y,
para estudiar, ``anios`` y ``estudios``. Códigos de salida: 0 hecho, 2 no se pudo o quedó algo cambiado (el informe dice
qué), 3 sin API.
"""

from __future__ import annotations

import argparse
import json
import math
import traceback
from pathlib import Path
from typing import Any

ESTUDIOS = ('ComLdf', 'ComSimoutage', 'ComRel3')


def _num(obj, attr) -> float | None:
    """El valor numérico de un atributo, o ``None`` si DIgSILENT no lo da: el PIT lo lista en ``faltantes`` (107:RF-4)
    en vez de rellenarlo."""
    if obj is None:
        return None
    try:
        v = float(obj.GetAttribute(attr))
    except Exception:  # noqa: BLE001 - justificado: la API de PowerFactory da errores propios por un atributo sin
        # resultados o que no existe en esta versión; se intenta leerlo como atributo de Python.
        try:
            v = float(getattr(obj, attr))
        except (AttributeError, TypeError, ValueError):
            return None  # justificado: el dato no está y queda en faltantes, nombrado (107:RF-4)
    return v if math.isfinite(v) else None


def _terminal(obj, lado: str):
    cub = getattr(obj, lado, None)
    return cub.GetParent() if cub is not None else None


def _id(obj) -> str | None:
    """107:RF-25: el id único de un elemento, su ruta desde la red a la que pertenece (``GetFullName`` desde el
    ``ElmNet``, con ``/``): ``<red>.ElmNet/<subestación>.ElmSubstat/1.ElmTerm``. El ``loc_name`` no basta: en un
    proyecto de transmisión cada subestación tiene sus barras «1», «2», «3»… Un objeto que no cuelga de una red (solo en
    un doble de pruebas) se identifica por su nombre."""
    if obj is None:
        return None
    try:
        completo = str(obj.GetFullName() or '')
    except Exception:  # noqa: BLE001 - justificado: la API de PowerFactory da errores propios; queda el nombre
        completo = ''
    partes = [p for p in completo.split('\\') if p]
    for i, parte in enumerate(partes):
        if parte.endswith('.ElmNet'):
            return '/'.join(partes[i:])
    return str(obj.loc_name)


def _barra(obj, lado: str) -> str | None:
    return _id(_terminal(obj, lado))


def _kv_barra(obj, lado: str) -> float | None:
    """La tensión nominal de la barra a la que se conecta: la red externa y la compensación no tienen tensión propia,
    y sin ella ``ambito.reunir`` las dejaría fuera del ámbito por tensión y la red quedaría sin su barra de suministro
    (107:RF-3)."""
    return _num(_terminal(obj, lado), 'uknom')


def _objeto(obj, attr):
    """107:RF-31: el objeto al que apunta un atributo (un nudo de control), o ``None``."""
    try:
        v = obj.GetAttribute(attr)
    except Exception:  # noqa: BLE001  # justificado: la API de PowerFactory da errores propios por un atributo que no
        # existe en esta versión; se intenta leerlo como atributo de Python.
        v = getattr(obj, attr, None)
    return v if hasattr(v, 'GetClassName') else None


def _lista(obj, attr) -> list:
    """107:RF-41: un atributo de lista de objetos (psym de un controlador de estación), o vacía."""
    try:
        v = obj.GetAttribute(attr)
    except Exception:  # noqa: BLE001  # justificado: la API de PowerFactory da errores propios por un atributo que no
        # existe en esta versión; se intenta leerlo como atributo de Python.
        v = getattr(obj, attr, None)
    return list(v) if isinstance(v, (list, tuple)) else []


def _estacion(maquina) -> dict:
    """107:RF-32: la máquina de un controlador de estación (``c_pstac``) en servicio y con control de tensión
    (``i_ctrl`` 0) regula el nudo del controlador (``rembar``) con su consigna (``usetp``); la consigna propia de la
    máquina no cuenta. En la copia de transmisión había 61: dos máquinas en paralelo con 1,000 y 1,002 dejaban su barra
    a 1,02, la del controlador. Sin controlador, o con otro modo, nada."""
    ctrl = _objeto(maquina, 'c_pstac')
    if ctrl is None or _fuera_de_servicio(ctrl) or _num(ctrl, 'i_ctrl') != 0:
        return {}
    nudo, consigna = _objeto(ctrl, 'rembar'), _num(ctrl, 'usetp')
    if nudo is None or consigna is None:
        return {}
    if _num(ctrl, 'i_droop') == 1 and (_num(ctrl, 'ddroop') or 0) > 0 and _num(nudo, 'm:u'):
        # 107:RF-40: con estatismo el controlador no deja su nudo en la consigna, como el SVC de RF-34: el STATCOM de
        # Pucallpa (1 % sobre 80 Mvar) lo dejaba en 0,9927 y con 1,000 el motor abierto subía el grupo 0,006 p.u.
        return {'barra_control': _id(nudo), 'vm_pu': _num(nudo, 'm:u'), 'estatismo_aproximado': True,
                'controlador': _id(ctrl)}
    return {'barra_control': _id(nudo), 'vm_pu': consigna, 'controlador': _id(ctrl)}


def _limites_q(obj, unidades: float, *, solo_resueltos: bool = False) -> dict[str, float]:
    """107:RF-31: los límites de Q en Mvar (convenio de generación): los que resuelve DIgSILENT con su curva de
    capacidad (c:Qmin, c:Qmax) o, si no los da, los nominales por unidad (cQ_min, cQ_max) por el número de unidades."""
    lo, hi = _num(obj, 'c:Qmin'), _num(obj, 'c:Qmax')
    if lo is not None and hi is not None:
        return {'q_min_mvar': lo, 'q_max_mvar': hi}
    if solo_resueltos:
        return {}
    lo, hi = _num(obj, 'cQ_min'), _num(obj, 'cQ_max')
    return {k: v * unidades for k, v in (('q_min_mvar', lo), ('q_max_mvar', hi)) if v is not None}


def _texto(obj, attr) -> str | None:
    """El valor de texto de un atributo, sin espacios, o ``None`` si DIgSILENT no lo da."""
    try:
        v = obj.GetAttribute(attr)
    except Exception:  # noqa: BLE001 - justificado: la API de PowerFactory da errores propios por un atributo que no
        # existe en esta versión; se intenta leerlo como atributo de Python.
        v = getattr(obj, attr, None)
    v = str(v).strip() if v is not None else ''
    return v or None


def _sin_vacios(e: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in e.items() if v is not None}


def _pct_cobre(pcu_kw: float | None, sn_mva: float | None) -> float | None:
    """La resistencia del ensayo de cortocircuito en %: pérdidas en el cobre entre la potencia nominal."""
    return 100.0 * pcu_kw / (1000.0 * sn_mva) if pcu_kw is not None and sn_mva else None


def _objetos(app, patron: str) -> list:
    return list(app.GetCalcRelevantObjects(patron) or [])


def _fuera_de_servicio(obj) -> bool:
    return _num(obj, 'outserv') == 1


#: 107:RF-27: nanofaradios por kilómetro de cada unidad que DIgSILENT puede declarar para ``cline`` (la del proyecto).
_A_NF_POR_KM = {'pf/km': 1e-3, 'nf/km': 1.0, 'uf/km': 1e3, 'µf/km': 1e3, 'μf/km': 1e3, 'mf/km': 1e6, 'f/km': 1e9}


def _potencia_de_carga_tr3(trafo, sn: dict) -> dict[str, float]:
    """107:RF-37: la potencia de referencia de la cargabilidad de cada devanado, la del elemento (Snom_h/m/l) cuando no
    es la del tipo: DIgSILENT carga sobre ella. En la copia de transmisión 20 trafos de tres devanados la tenían distinta
    (132 MVA frente a 80 del tipo) y el motor abierto daba 70,5 % donde DIgSILENT da 42,7 %, con el mismo flujo. La
    impedancia sigue en la base del tipo."""
    out = {}
    for x, clave in (('h', 'sn_carga_hv_mva'), ('m', 'sn_carga_mv_mva'), ('l', 'sn_carga_lv_mva')):
        s_elm = _num(trafo, f'Snom_{x}')
        if s_elm and sn.get(x) and abs(s_elm - sn[x]) > 1e-6:
            out[clave] = s_elm
    return out


def _corriente_nominal_ka(linea, tipo) -> float | None:
    """107:RF-36: la corriente nominal de un circuito de la línea, la del tipo (sline) por el factor de reducción del
    elemento (fline), como la usa DIgSILENT en su cargabilidad (Inom_a = sline · fline · nlnum). En la copia de
    transmisión 27 líneas tenían fline entre 0,19 y 1,4, y con la sline sola el motor abierto daba hasta 47 puntos menos
    de carga. Sin fline legible, 1."""
    sline = _num(tipo, 'sline')
    if sline is None:
        return None
    fline = _num(linea, 'fline')
    return sline * (fline if fline and fline > 0 else 1.0)


#: 107:RF-35: µS/km por unidad de la conductancia del tipo de línea (``gline``).
_A_US_POR_KM = {'us/km': 1.0, 'µs/km': 1.0, 'ms/km': 1e3, 'ns/km': 1e-3, 's/km': 1e6}


def _conductancia_us_km(tipo) -> float | None:
    """107:RF-35: la conductancia del tipo de línea en µS/km, desde la unidad que declara el proyecto; sin unidad legible,
    la de fábrica de DIgSILENT (µS/km). En la copia de transmisión 67 tipos la traían y, sin ella, el motor abierto
    perdía unos 100 MW de pérdidas: la máquina de referencia generaba 110 MW menos que en DIgSILENT."""
    g = _num(tipo, 'gline')
    if not g:
        return None
    try:
        unidad = str(tipo.GetAttributeUnit('gline') or '').strip().lower()
    except Exception:  # noqa: BLE001  # justificado: un doble o una versión sin la función; queda la unidad de fábrica
        unidad = ''
    return g * _A_US_POR_KM.get(unidad, 1.0)


def _capacitancia_nf_km(tipo) -> float | None:
    """107:RF-27: la capacitancia del tipo de línea en nF/km, desde la unidad que declara el proyecto
    (``GetAttributeUnit``). En la copia de transmisión del 22-11 venía en nF/km y se tomaba como µF/km: 1 000 veces la
    capacidad. Sin unidad legible, la de fábrica de DIgSILENT (µF/km)."""
    c = _num(tipo, 'cline')
    if c is None:
        return None
    try:
        unidad = str(tipo.GetAttributeUnit('cline') or '').strip().lower()
    except Exception:  # noqa: BLE001 - justificado: un doble o una versión sin la función; queda la unidad de fábrica
        unidad = ''
    return c * _A_NF_POR_KM.get(unidad, 1e3)


def _impedancia_del_elemento(lineas: list, exportados: list[dict[str, Any]]) -> None:
    """107:RF-239: una línea cuyo tipo no da ``rline`` ni ``xline`` (un tipo de torre ``TypTow`` o geométrico
    ``TypGeo``, un cable ``TypCabsys``, o una línea por tramos sin tipo propio) sale con la impedancia que DIgSILENT
    calcula para el elemento: ``R1`` y ``X1`` en ohmios, ``B1`` en µS, ``Inom_a`` y ``Unom``, repartidos por su largo.
    En la copia del área del 21-12 eran 292 líneas; sin ellas, el cortocircuito del motor abierto dejaba 504 barras
    casi sin corriente. La capacitancia sale de ``B1`` con la frecuencia de las líneas con tipo (la de la red). Con
    varios circuitos (``nlnum`` > 1) no se sabe si DIgSILENT da el valor de uno o del conjunto: queda en faltantes."""
    frecuencias = [float(e['f_hz']) for e in exportados if e.get('tipo') == 'linea' and e.get('f_hz')]
    for ln, datos in lineas:
        largo = datos.get('longitud_km')
        if not largo or largo <= 0 or (datos.get('paralelo') or 1) > 1:
            continue
        r1, x1, b1 = _num(ln, 'R1'), _num(ln, 'X1'), _num(ln, 'B1')
        if r1 is None or x1 is None:
            continue
        datos['r_ohm_per_km'], datos['x_ohm_per_km'] = r1 / largo, x1 / largo
        f = datos.get('f_hz') or (frecuencias[0] if frecuencias else None)
        if b1 is not None and f:
            datos['c_nf_per_km'] = b1 / (2 * math.pi * f) / largo * 1e3
            datos['f_hz'] = f
        if datos.get('kv') is None:
            datos['kv'] = _num(ln, 'Unom') or _kv_barra(ln, 'bus1')
        # La corriente de un TypTow no es su «sline» (L-6524A: sline 1 kA, Inom_a 0,575 kA): la que carga DIgSILENT.
        datos['max_i_ka'] = _num(ln, 'Inom_a') or datos.get('max_i_ka')


def _abiertos(obj, lados: tuple[tuple[str, str], ...]) -> list[str] | None:
    """107:RF-27: los lados (con el nombre del contrato) cuyo cubículo tiene un interruptor (``StaSwitch``) abierto:
    DIgSILENT deja la rama desconectada de ese lado aunque esté en servicio."""
    out = []
    for attr, clave in lados:
        cub = getattr(obj, attr, None)
        contenido = getattr(cub, 'GetContents', None)
        if contenido is None:
            continue
        try:
            interruptores = contenido('*.StaSwitch') or []
        except Exception:  # noqa: BLE001  # justificado: un cubículo sin contenido legible no se supone abierto
            continue
        if any(_num(s, 'on_off') == 0 for s in interruptores):
            out.append(clave)
    return out or None


def _paralelo(obj, attr: str) -> int | None:
    """107:RF-27: las unidades en paralelo (``nlnum``, ``ntnum``, ``nt3nm``) cuando son más de una."""
    n = _num(obj, attr)
    return int(n) if n is not None and n > 1 else None


def _toma(tipo, elemento, lado: str, du: str, neutro: str, pos: str, minimo: str, maximo: str) -> dict[str, Any]:
    """107:RF-27: la toma de un devanado: posición del elemento, escalón, neutro y límites del tipo."""
    paso = _num(tipo, du)
    if not paso:
        return {}
    return {'tap_side': lado, 'tap_step_percent': paso, 'tap_neutral': _num(tipo, neutro), 'tap_pos': _num(elemento, pos),
            'tap_min': _num(tipo, minimo), 'tap_max': _num(tipo, maximo)}


_LADOS_CONTROL = {0: 'hv', 1: 'lv'}, {0: 'hv', 1: 'mv', 2: 'lv'}


def _regulacion_de_la_toma(tr, toma: dict, *, tres: bool) -> dict[str, Any]:
    """107:RF-251: la toma automática (``ntrcn`` = 1) con control de tensión: el lado que regula (``t2ldc``, ``t3ldc``),
    su barra si es remota (``i_rem``, ``p_rem``) y la banda (``usp_low``, ``usp_up``); con el cambiador continuo
    (``i_cont`` = 1), medio escalón a cada lado de la consigna. La posición es la del flujo hecho (``c:nntap``), porque
    ``nntap`` es solo la inicial. Un trafo que sigue a otro (EXT) o que regula P o Q sale con su toma fija."""
    if not toma or _num(tr, 'ntrcn') != 1:
        return {}
    modo = getattr(tr, 'imldc', None)
    lado = _LADOS_CONTROL[tres].get(int(_num(tr, 't3ldc' if tres else 't2ldc') or 0))
    if modo not in (None, 0, '', 'V') or lado is None:
        return {}
    if tres and _num(tr, 'ictrlside') not in (None, {'hv': 0, 'mv': 1, 'lv': 2}[toma['tap_side']]):
        return {}                                       # el control es de otra toma, que no es la exportada
    minimo, maximo = _num(tr, 'usp_low'), _num(tr, 'usp_up')
    if _num(tr, 'i_cont') == 1:
        consigna = _num(tr, 'usetp')
        medio = abs(toma['tap_step_percent']) / 200
        minimo, maximo = (None, None) if consigna is None else (consigna - medio, consigna + medio)
    if _num(tr, 'uset_mode') == 1:
        minimo = maximo = None                          # la banda es la de la barra: el motor lo avisa y no regula
    remota = _objeto(tr, 'p_rem') if _num(tr, 'i_rem') == 1 else None
    pos = _num(tr, f"c:n3tap_{toma['tap_side'][0]}" if tres else 'c:nntap')
    return {'reg_lado': lado, 'reg_barra': None if remota is None else _id(remota), 'reg_vm_min_pu': minimo,
            'reg_vm_max_pu': maximo, **({} if pos is None else {'tap_pos': pos})}


def _desfase(grupo) -> float | None:
    """107:RF-28: el desfase en grados de un grupo horario de DIgSILENT (``nt2ag``, ``nt3ag_*``): 30° por hora."""
    return None if grupo is None else (30.0 * grupo) % 360.0


_PARES_TR3 = (('h', 'vk_hv_percent', 'vkr_hv_percent'), ('m', 'vk_mv_percent', 'vkr_mv_percent'),
              ('l', 'vk_lv_percent', 'vkr_lv_percent'))


def _vk_tr3(tipo, elemento, sn: dict) -> dict[str, float | None]:
    """107:RF-30: las tensiones de cortocircuito de los tres pares (AT-MT, MT-BT, BT-AT) en la toma en que está el
    trafo. Con la impedancia dependiente de la toma (``itapzdep`` = 1), DIgSILENT no usa las nominales (``uktr3_*``,
    ``uktrr3_*``) sino las de la toma: las de la mínima (``uktr3mn_*``) y la máxima (``uktr3mx_*``) en los extremos y,
    entre el neutro y cada extremo, la interpolación lineal. En la copia de transmisión, un trafo de tres devanados de
    prueba estaba en la toma máxima de alta con vk de MT-BT de 10,2 % en vez de 1,7 %: con las nominales el punto
    estrella caía junto a media y no junto a alta, y el motor abierto metía ~460 MW entre media y baja."""
    out: dict[str, float | None] = {}
    for x, vk, vkr in _PARES_TR3:
        out[vk] = _num(tipo, f'uktr3_{x}')
        # La parte resistiva de cada par sobre la potencia del par, como DIgSILENT (``uktrr3_*`` = ``pcut3_*`` /
        # (10 · potencia del par)): con la de un solo devanado, la de MT-BT de un trafo de 240/240/80 MVA salía con
        # 0,052 % en vez de 0,156 % (sonda del 22-11).
        out[vkr] = _pct_cobre(_num(tipo, f'pcut3_{x}'), _potencia_del_par(sn, x))
    lado = next((x for x in 'hml' if _num(tipo, f'du3tp_{x}')), None)
    pos = _num(elemento, f'n3tap_{lado}') if lado else None
    if pos is None:
        return out
    neutro = _num(tipo, f'n3tp0_{lado}') or 0.0
    if _num(tipo, 'itapzdep') == 1:
        _vk_de_la_toma(out, tipo, lado, pos, neutro)
    if _num(tipo, 'itapos') == 0:
        _impedancia_fija_en_ohmios(out, sn, lado, 1 + (pos - neutro) * _num(tipo, f'du3tp_{lado}') / 100)
    return out


def _vk_de_la_toma(out: dict, tipo, lado: str, pos: float, neutro: float) -> None:
    """107:RF-30: con ``itapzdep`` = 1, las vk y vkr de la toma: las del extremo y, entre el neutro y él, la
    interpolación lineal."""
    minimo, maximo = _num(tipo, f'n3tmn_{lado}'), _num(tipo, f'n3tmx_{lado}')
    if pos > neutro and maximo is not None and maximo > neutro:
        extremo, fraccion = 'mx', min(1.0, (pos - neutro) / (maximo - neutro))
    elif pos < neutro and minimo is not None and minimo < neutro:
        extremo, fraccion = 'mn', min(1.0, (neutro - pos) / (neutro - minimo))
    else:
        return
    for x, vk, vkr in _PARES_TR3:
        for clave, del_extremo in ((vk, _num(tipo, f'uktr3{extremo}_{x}')), (vkr, _num(tipo, f'uktrr3{extremo}_{x}'))):
            nominal = out[clave]
            if nominal is not None and del_extremo is not None:
                out[clave] = nominal + (del_extremo - nominal) * fraccion


def _impedancia_fija_en_ohmios(out: dict, sn: dict, lado: str, t: float) -> None:
    """107:RF-38: con la toma en el punto estrella (``itapos`` = 0 en el tipo, lo que el conversor de pandapower desde
    DIgSILENT lee como ``tap_at_star_point``), DIgSILENT pone la relación de la toma entre la estrella y la rama del
    devanado, que queda así en ohmios de su lado; el exportador da la toma en el borne, donde pandapower deja esa rama
    en p.u. de la tensión de la toma (la escala con t²). Para que den lo mismo, la rama sale dividida por t² y las
    otras dos quedan: se pasan los tres pares a estrella sobre la potencia de alta, se corrige la rama y se vuelven a
    los pares en la base de cada par (``tap_at_star_point`` de pandapower 3.5 no cambiaba el flujo con la toma). En la
    copia de transmisión, dos trafos de 200/62,46 kV en la toma +2 (t = 1,1) llevaban con las tensiones de DIgSILENT
    94,4 MW cada uno donde DIgSILENT da 116,5; con la rama en ohmios, 116,5, y su red de 60 kV quedaba ±50 MW
    descuadrada; los de la misma ficha con la toma en el borne ya cuadraban."""
    if abs(t - 1.0) < 1e-12:
        return
    base = sn.get('h')
    pares = {x: _potencia_del_par(sn, x) for x in 'hml'}
    if not base or not all(pares.values()):
        return
    i = 'hml'.index(lado)
    for claves in (('vk_hv_percent', 'vk_mv_percent', 'vk_lv_percent'),
                   ('vkr_hv_percent', 'vkr_mv_percent', 'vkr_lv_percent')):
        if any(out.get(k) is None for k in claves):
            continue
        hm, ml, lh = (out[k] * base / pares[x] for k, x in zip(claves, 'hml'))
        z = [(hm + lh - ml) / 2, (hm + ml - lh) / 2, (ml + lh - hm) / 2]
        z[i] /= t * t
        for k, x, par in zip(claves, 'hml', ((0, 1), (1, 2), (2, 0))):
            out[k] = (z[par[0]] + z[par[1]]) * pares[x] / base


def _potencia_del_par(sn: dict, x: str) -> float | None:
    """107:RF-30: la potencia de referencia del par que DIgSILENT nombra por su primer devanado: AT-MT («h») en
    min(AT, MT), MT-BT («m») en min(MT, BT) y BT-AT («l») en min(BT, AT)."""
    otro = {'h': 'm', 'm': 'l', 'l': 'h'}[x]
    vals = [v for v in (sn.get(x), sn.get(otro)) if v]
    return min(vals) if vals else None


def _desfases_tr3(tipo) -> dict[str, float]:
    """107:RF-28: el desfase de media y de baja de un trafo de tres devanados, relativo al de alta, como lo pide
    pandapower (``shift_mv_degree``, ``shift_lv_degree``)."""
    h = _num(tipo, 'nt3ag_h') or 0.0
    out = {}
    for lado, clave in (('m', 'shift_mv_degree'), ('l', 'shift_lv_degree')):
        g = _num(tipo, f'nt3ag_{lado}')
        if g is not None:
            out[clave] = _desfase(g - h)
    return out


def _activar_caso(app, origen: dict) -> str:
    """107:RF-243: activa el caso ``{carpeta, caso}`` de la copia. El nombre solo no basta (se repite entre carpetas) y
    el caso con que se abre el proyecto no es el del estudio: el 23-12 el del periodo anterior se abría en 2020."""
    estudios = app.GetProjectFolder('study')
    carpeta = estudios
    for parte in [x for x in str(origen.get('carpeta') or '').replace('\\', '/').split('/') if x]:
        carpeta = next((x for x in carpeta.GetContents('*.IntPrjfolder') + carpeta.GetContents('*.IntFolder')
                        if str(x.loc_name) == parte), None)
        if carpeta is None:
            raise ValueError(f'el proyecto no tiene la carpeta de casos {origen["carpeta"]!r}')
    caso = _de_nombre(carpeta, 'IntCase', str(origen['caso']))
    if caso is None:
        raise ValueError(f'el proyecto no tiene el caso {origen["carpeta"]}/{origen["caso"]}')
    caso.Activate()
    return str(caso.loc_name)


def _demanda_del_sistema(app, out: list[dict[str, Any]], cargas_area: dict[str, dict], comun: dict, fuente, ident) -> None:
    """107:RF-243: las cargas del proyecto en la red exportada. Las del área (``cargas_area``: carga → código del F-121,
    SET y parte) marcan su barra como barra de carga, sin su P: la da el F-100. Las demás y las máquinas de Q constante
    entran como inyección con la P y la Q del caso: sin ellas el motor abierto resolvía el sistema con toda su
    generación y sin sus 9 800 MW de carga."""
    por_id = {e['id']: e for e in out if e['tipo'] == 'barra'}
    vistas: dict[str, int] = {}
    for c in _objetos(app, '*.ElmLod'):
        nombre = str(c.loc_name)
        if nombre in cargas_area:
            vistas[nombre] = vistas.get(nombre, 0) + 1
            barra = por_id.get(_barra(c, 'bus1') or '')
            if barra is None:
                raise ValueError(f'la carga {nombre!r} del área no tiene barra en la red exportada')
            if barra.get('barra_f121') == cargas_area[nombre]['barra_f121']:
                # Dos cargas de la misma barra se reparten su F-121: la barra lleva la suma de sus partes.
                barra['parte_f121'] += cargas_area[nombre]['parte_f121']
                continue
            if barra.get('barra_f121'):
                raise ValueError(f'{barra["id"]}: la barra lleva dos cargas del F-121 ({barra["barra_f121"]} y '
                                 f'{cargas_area[nombre]["barra_f121"]})')
            barra.update({'rol': 'carga', **cargas_area[nombre]})
            continue
        if _fuera_de_servicio(c) or _abiertos(c, (('bus1', 'barra'),)):
            continue
        # m:Psum es la trifásica en cualquier flujo; sin flujo hecho, la consigna con su escala.
        p, q = _num(c, 'm:Psum:bus1'), _num(c, 'm:Qsum:bus1')
        if p is None or q is None:
            escala = _num(c, 'scale0')
            escala = 1.0 if escala is None else escala
            p, q = (_num(c, 'plini') or 0.0) * escala, (_num(c, 'qlini') or 0.0) * escala
        if p or q:
            out.append(_sin_vacios({**ident(c), 'tipo': 'red_externa', 'barra': _barra(c, 'bus1'),
                                    'kv': _kv_barra(c, 'bus1'), 'vm_pu': 1.0, 'tipo_barra': 'PQ', 'p_mw': -p,
                                    'q_mvar': -q, 'carga_del_sistema': True, **comun, 'fuente': fuente(c)}))
    mal = sorted(n for n in cargas_area if vistas.get(n, 0) != 1)
    if mal:
        raise ValueError('cargas del área que no están una sola vez en el caso: '
                         + ', '.join(f'{n} ({vistas.get(n, 0)})' for n in mal))
    for patron in ('*.ElmSym', '*.ElmGenstat'):
        for m in _objetos(app, patron):
            if (_fuera_de_servicio(m) or _num(m, 'ip_ctrl') == 1 or _texto(m, 'av_mode') == 'constv'
                    or _abiertos(m, (('bus1', 'barra'),))):
                continue
            unidades = _num(m, 'ngnum') or 1.0
            p, q = (_num(m, 'pgini') or 0.0) * unidades, (_num(m, 'qgini') or 0.0) * unidades
            if p or q:
                base = ident(m)
                out.append(_sin_vacios({**base, 'id': f'{base["id"]}#pq', 'tipo': 'red_externa',
                                        'barra': _barra(m, 'bus1'), 'kv': _kv_barra(m, 'bus1'), 'vm_pu': 1.0,
                                        'tipo_barra': 'PQ', 'p_mw': p, 'q_mvar': q, **comun, 'fuente': fuente(m)}))


def exportar_red(app, plan: dict) -> list[dict[str, Any]]:
    """Los elementos del proyecto activo en el contrato ``RedArea`` (claves de ``REQUERIDOS``), cada uno con su id
    único (``_id``) y su nombre (107:RF-25)."""
    area, titular = str(plan['area']), str(plan['titular'])
    proyecto = str(plan.get('project') or '')
    comun = {'areas': [area], 'titular': titular}

    def fuente(o):
        return {'proyecto': proyecto, 'objeto': o.GetFullName()}

    def ident(o):
        return {'id': _id(o), 'nombre': str(o.loc_name)}

    out: list[dict[str, Any]] = []
    # 107:RF-43: lo que se exporta de máquinas, SVC, compensación y controladores es lo que resuelve el flujo (c:Qmin,
    # c:Qmax, m:Q, m:u). El 24-11, con la copia AD08 recién activada y sin flujo, los SVC salieron con sus nominales
    # (un reactor de 50 Mvar como capacitivo [0, 50]) y el motor abierto quedó a 0,011 p.u. de mediana de DIgSILENT;
    # el 22-11, con el flujo hecho, a 3 barras fuera de 0,005 p.u. Sin flujo resuelto no se inventa nada: el SVC sale
    # sin límites y marcado.
    resuelto = bool(_ejecutar(app, 'ComLdf').get('hecho'))
    for b in _objetos(app, '*.ElmTerm'):
        # 107:RF-245: con las cargas del área, la tensión y el ángulo resueltos, para la frontera con el sistema.
        res = ({'vm_res_pu': _num(b, 'm:u'), 'va_res_grados': _num(b, 'm:phiu')}
               if resuelto and plan.get('cargas_area') else {})
        out.append(_sin_vacios({**ident(b), 'tipo': 'barra', 'kv': _num(b, 'uknom'), **res, **comun,
                                'fuente': fuente(b)}))
    for g in _objetos(app, '*.ElmXnet'):
        # El tipo de barra (``bustp``: SL, PV o PQ) dice cuál es la referencia cuando hay varias (107:RF-3); la
        # consigna de potencia, con qué entra una red externa PQ o PV que no es la referencia (107:RF-25).
        out.append(_sin_vacios({**ident(g), 'tipo': 'red_externa', 'barra': _barra(g, 'bus1'),
                                'kv': _kv_barra(g, 'bus1'), 'vm_pu': _num(g, 'usetp'),
                                'tipo_barra': _texto(g, 'bustp'), 'p_mw': _num(g, 'pgini'),
                                'q_mvar': _num(g, 'qgini'),
                                # 107:RF-65: la S″k máxima y la R/X de la red equivalente, para IEC 60909 (107:RF-61).
                                's_sc_max_mva': _num(g, 'snss'), 'rx_max': _num(g, 'rntxn'),
                                **comun, 'fuente': fuente(g)}))
    for patron in ('*.ElmSym', '*.ElmGenstat'):
        # 107:RF-25: la máquina de referencia del flujo (``ip_ctrl``) es la barra de suministro cuando la referencia
        # del proyecto no es una red externa. Las demás máquinas no se exportan: su generación es inyección del caso.
        for m in _objetos(app, patron):
            if _fuera_de_servicio(m):
                continue
            if _num(m, 'ip_ctrl') == 1:
                out.append(_sin_vacios({**ident(m), 'tipo': 'red_externa', 'barra': _barra(m, 'bus1'),
                                        'kv': _kv_barra(m, 'bus1'), 'vm_pu': _num(m, 'usetp'), 'tipo_barra': 'SL',
                                        'maquina_referencia': True, **comun, 'fuente': fuente(m)}))
            elif _texto(m, 'av_mode') == 'constv':
                # 107:RF-31: la máquina con control de tensión es un nudo PV con su consigna, su potencia y sus límites
                # de Q; como inyección fija con la Q que dio DIgSILENT, el motor abierto no convergía desde arranque
                # plano en la copia de transmisión (255 máquinas), y como PV sí. La de Q constante sigue siendo
                # inyección del caso.
                unidades = _num(m, 'ngnum') or 1.0
                p = _num(m, 'pgini')
                out.append(_sin_vacios({**ident(m), 'tipo': 'red_externa', 'barra': _barra(m, 'bus1'),
                                        'kv': _kv_barra(m, 'bus1'), 'vm_pu': _num(m, 'usetp'), 'tipo_barra': 'PV',
                                        'p_mw': None if p is None else p * unidades, **_limites_q(m, unidades),
                                        'maquina': True, **_estacion(m), **comun, 'fuente': fuente(m)}))
    for m in _objetos(app, '*.ElmSym'):
        # 107:RF-238, T73: toda máquina síncrona en servicio aporta al cortocircuito con su x″d (IEC 60909-0, 3.6), sea
        # cual sea su control en el flujo. El 09-12 la copia de transmisión traía 242 y ninguna red externa con S″k: el
        # motor abierto se quedó sin comparar con ComShc.
        if _fuera_de_servicio(m):
            continue
        tipo, unidades = _objeto(m, 'typ_id'), _num(m, 'ngnum') or 1.0
        sgn = _num(tipo, 'sgn')
        out.append(_sin_vacios({**ident(m), 'tipo': 'maquina_cc', 'clase': 'sincrona', 'barra': _barra(m, 'bus1'),
                                'kv': _kv_barra(m, 'bus1'), 'sn_mva': None if sgn is None else sgn * unidades,
                                'vn_kv': _num(tipo, 'ugn'), 'xdss_pu': _num(tipo, 'xdss'),
                                'rdss_pu': _num(tipo, 'rstr'), 'cos_phi': _num(tipo, 'cosn'), **comun,
                                'fuente': fuente(m)}))
    for m in _objetos(app, '*.ElmGenstat'):
        # 107:RF-238: el generador estático aporta k veces su corriente nominal (IEC 60909-0:2016, 6.6, ``Kfactor`` de
        # DIgSILENT). Sin k no se supone: queda en faltantes del cortocircuito.
        if _fuera_de_servicio(m):
            continue
        sgn = _num(m, 'sgn')
        unidades = _num(m, 'ngnum') or 1.0
        out.append(_sin_vacios({**ident(m), 'tipo': 'maquina_cc', 'clase': 'estatica', 'barra': _barra(m, 'bus1'),
                                'kv': _kv_barra(m, 'bus1'), 'sn_mva': None if sgn is None else sgn * unidades,
                                'k_sc': _num(m, 'Kfactor'), **comun, 'fuente': fuente(m)}))
    # 107:RF-41: el controlador de estación de cada SVC, por si el SVC no lo enlaza en c_pstac (los controladores de la
    # copia de transmisión nombran sus equipos en psym).
    ctrl_de_svc = {_id(x): c for c in _objetos(app, '*.ElmStactrl')
                   for x in (_lista(c, 'psym') or []) if hasattr(x, 'GetClassName') and x.GetClassName() == 'ElmSvs'}
    for s in _objetos(app, '*.ElmSvs'):
        # 107:RF-28: el SVC regula la tensión de su barra: nudo PV sin potencia activa, con su consigna (usetp) y sus
        # límites de Q (qmax capacitiva; qmin, la inductiva, en negativo). En la copia de transmisión había 13, de hasta
        # 315 Mvar en 500 kV, y no se exportaban.
        if _fuera_de_servicio(s) or _abiertos(s, (('bus1', 'barra'),)):
            continue
        base = {**ident(s), 'tipo': 'red_externa', 'barra': _barra(s, 'bus1'), 'kv': _kv_barra(s, 'bus1'),
                'vm_pu': _num(s, 'usetp'), 'p_mw': 0.0, 'compensador': True, **comun, 'fuente': fuente(s)}
        if _num(s, 'i_ctrl') == 2:
            # 107:RF-31: con control de Q, el SVC da su Q (qsetp, convenio de generación) y no regula tensión.
            out.append(_sin_vacios({**base, 'tipo_barra': 'PQ', 'q_mvar': _num(s, 'qsetp') or 0.0}))
            continue
        ctrl = _objeto(s, 'c_pstac') or ctrl_de_svc.get(_id(s))
        if (ctrl is not None and not _fuera_de_servicio(ctrl) and _num(ctrl, 'i_ctrl') == 1
                and _num(s, 'm:Qsum:bus1') is not None):
            # 107:RF-41: un controlador de estación que regula Q (i_ctrl 1) manda sobre la consigna de tensión del SVC:
            # entrega la Q que resolvió DIgSILENT (m:Q, convenio de carga). El del horno de Aceros mantenía 0 Mvar en su
            # cubículo de 220 kV absorbiendo 163,9; como PV a 1,000 el motor abierto subía la barra 0,018 p.u.
            # 082:RF-29: m:Qsum, la de sus tres fases también si el flujo fue desequilibrado (m:Q es entonces la de una).
            out.append(_sin_vacios({**base, 'tipo_barra': 'PQ', 'q_mvar': -_num(s, 'm:Qsum:bus1'),
                                    'controlador': _id(ctrl), 'q_resuelta': True}))
            continue
        # 107:RF-43: los límites del SVC son los que resuelve DIgSILENT con la tensión; sus nominales no dicen qué parte es
        # inductiva y cuál capacitiva (qmax es el reactor en los TCR de la copia AD08), así que sin flujo no se usan.
        limites = (_limites_q(s, 1.0, solo_resueltos=True) if resuelto else {}) or {'limites_q_sin_resolver': True}
        # 107:RF-31: el SVC regula un nudo remoto (``p_rem``, la barra de alta en los 13 de la copia de transmisión) y
        # sus límites son los que resuelve DIgSILENT con la tensión (c:Qmin, c:Qmax), si los da; el estatismo se
        # exporta para que se vea, y el motor abierto lo avisa.
        remoto = _objeto(s, 'p_rem')
        estatismo = _num(s, 'ddroop') or None
        if estatismo and _num(s, 'i_droop') == 1 and remoto is not None and _num(remoto, 'm:u'):
            # 107:RF-34: con estatismo el SVC no deja su nudo en la consigna (en la copia de transmisión, 0,9947 con
            # 1,000) y ninguna fórmula con sus atributos reproducía lo medido: se exporta el punto de operación que
            # resolvió DIgSILENT en esa misma red, la tensión del nudo, y el motor abierto lo avisa.
            base = {**base, 'vm_pu': _num(remoto, 'm:u'), 'estatismo_aproximado': True}
        out.append(_sin_vacios({**base, 'tipo_barra': 'PV', **limites,
                                'barra_control': _id(remoto) if remoto is not None else None,
                                'estatismo_pct': estatismo}))
    for c in _objetos(app, '*.ElmCoup'):
        # 107:RF-25: el acoplamiento une dos barras de la subestación; abierto, se exporta igual con su estado. Sin
        # estado legible no se supone: queda sin ``cerrado`` y el PIT lo lista en faltantes (107:RF-4).
        if _fuera_de_servicio(c):
            continue
        estado_c = _num(c, 'on_off')
        out.append(_sin_vacios({**ident(c), 'tipo': 'union', 'desde': _barra(c, 'bus1'), 'hasta': _barra(c, 'bus2'),
                                'kv': _kv_barra(c, 'bus1'),
                                'cerrado': None if estado_c is None else estado_c == 1, **comun,
                                'fuente': fuente(c)}))
    for patron, attr_r, attr_x, signo in (('*.ElmScap', 'rcap', 'xcap', -1.0), ('*.ElmSind', 'rrea', 'xrea', 1.0)):
        # 107:RF-26: los condensadores y las reactancias serie son ramas: en la copia de transmisión del 21-11 el Sur
        # solo llegaba a la referencia por las líneas de 500 kV con condensadores serie, y sin ellos quedaban sin
        # suministro 1 499 barras con tensión en DIgSILENT. La reactancia de un condensador (``xcap``, en ohmios) es
        # capacitiva: X negativa. Sin resistencia declarada (el ``ElmScap`` no la trae), 0. Sin reactancia no se
        # supone: queda en faltantes (RF-4).
        for s in _objetos(app, patron):
            if _fuera_de_servicio(s):
                continue
            x = _num(s, attr_x)
            out.append(_sin_vacios({**ident(s), 'tipo': 'serie', 'desde': _barra(s, 'bus1'), 'hasta': _barra(s, 'bus2'),
                                    'kv': _kv_barra(s, 'bus1'), 'r_ohm': _num(s, attr_r) or 0.0,
                                    'x_ohm': None if x is None else signo * x, **comun, 'fuente': fuente(s)}))
    lineas_del_elemento = []
    for ln in _objetos(app, '*.ElmLne'):
        if _fuera_de_servicio(ln):                     # 107:RF-27: lo que DIgSILENT tiene fuera no se modela
            continue
        t = getattr(ln, 'typ_id', None)
        datos = {
            **ident(ln), 'tipo': 'linea', 'desde': _barra(ln, 'bus1'), 'hasta': _barra(ln, 'bus2'),
            'kv': _num(t, 'uline'), 'longitud_km': _num(ln, 'dline'), 'r_ohm_per_km': _num(t, 'rline'),
            'x_ohm_per_km': _num(t, 'xline'), 'c_nf_per_km': _capacitancia_nf_km(t), 'f_hz': _num(t, 'frnom'),
            'g_us_per_km': _conductancia_us_km(t),
            'max_i_ka': _corriente_nominal_ka(ln, t), 'paralelo': _paralelo(ln, 'nlnum'),
            'abierto_en': _abiertos(ln, (('bus1', 'desde'), ('bus2', 'hasta'))), **comun, 'fuente': fuente(ln)}
        if datos['r_ohm_per_km'] is None or datos['x_ohm_per_km'] is None:
            lineas_del_elemento.append((ln, datos))
        out.append(datos)
    _impedancia_del_elemento(lineas_del_elemento, out)
    for i, e in enumerate(out):
        if e.get('tipo') == 'linea':
            out[i] = _sin_vacios(e)
    for tr in _objetos(app, '*.ElmTr2'):
        if _fuera_de_servicio(tr):
            continue
        t = getattr(tr, 'typ_id', None)
        sn = _num(t, 'strn')
        lado = 'lv' if _num(t, 'tap_side') == 1 else 'hv'
        toma = _toma(t, tr, lado, 'dutap', 'nntap0', 'nntap', 'ntpmn', 'ntpmx')
        out.append(_sin_vacios({
            'paralelo': _paralelo(tr, 'ntnum'), 'abierto_en': _abiertos(tr, (('bushv', 'hv'), ('buslv', 'lv'))),
            'shift_degree': _desfase(_num(t, 'nt2ag')),
            **toma, **_regulacion_de_la_toma(tr, toma, tres=False),
            **ident(tr), 'tipo': 'trafo2', 'hv': _barra(tr, 'bushv'), 'lv': _barra(tr, 'buslv'),
            'kv': _num(t, 'utrn_h'), 'sn_mva': sn, 'vn_hv_kv': _num(t, 'utrn_h'), 'vn_lv_kv': _num(t, 'utrn_l'),
            'vk_percent': _num(t, 'uktr'), 'vkr_percent': _pct_cobre(_num(t, 'pcutr'), sn),
            'pfe_kw': _num(t, 'pfe'), 'i0_percent': _num(t, 'curmg'), **comun, 'fuente': fuente(tr)}))
    for tr in _objetos(app, '*.ElmTr3'):
        if _fuera_de_servicio(tr):
            continue
        t = getattr(tr, 'typ_id', None)
        sn = {x: _num(t, f'strn3_{x}') for x in 'hml'}
        toma3 = next((d for d in (_toma(t, tr, nombre, f'du3tp_{x}', f'n3tp0_{x}', f'n3tap_{x}', f'n3tmn_{x}', f'n3tmx_{x}')
                                  for x, nombre in (('h', 'hv'), ('m', 'mv'), ('l', 'lv'))) if d), {})
        # DIgSILENT da la tensión de cortocircuito por par de devanados (AT-MT, MT-BT, BT-AT), como pandapower.
        out.append(_sin_vacios({
            **ident(tr), 'tipo': 'trafo3', 'hv': _barra(tr, 'bushv'), 'mv': _barra(tr, 'busmv'),
            'lv': _barra(tr, 'buslv'), 'kv': _num(t, 'utrn3_h'),
            'sn_hv_mva': sn['h'], 'sn_mv_mva': sn['m'], 'sn_lv_mva': sn['l'],
            'vn_hv_kv': _num(t, 'utrn3_h'), 'vn_mv_kv': _num(t, 'utrn3_m'), 'vn_lv_kv': _num(t, 'utrn3_l'),
            **_vk_tr3(t, tr, sn),
            'pfe_kw': _num(t, 'pfe'), 'i0_percent': _num(t, 'curm3'), 'paralelo': _paralelo(tr, 'nt3nm'),
            **_potencia_de_carga_tr3(tr, sn),
            'abierto_en': _abiertos(tr, (('bushv', 'hv'), ('busmv', 'mv'), ('buslv', 'lv'))), **toma3,
            **_regulacion_de_la_toma(tr, toma3, tres=True),
            **_desfases_tr3(t), **comun,
            'fuente': fuente(tr)}))
    for q in _objetos(app, '*.ElmShnt'):
        if _fuera_de_servicio(q) or _abiertos(q, (('bus1', 'barra'),)):
            continue
        # 107:RF-27: la Q real con sus escalones en servicio (``Qact``); la de una reactancia (shtype 1), inductiva. Con
        # ``qcapn`` las 87 reactancias de la copia de transmisión (hasta 120 Mvar en 500 kV) salían con 0.
        q_real = _num(q, 'Qact')
        if q_real is None:
            q_real = _num(q, 'qcapn')
        if q_real is not None and _num(q, 'shtype') == 1:
            q_real = -abs(q_real)
        # 107:RF-39: Qact es la de su nominal propia (ushnm); el motor abierto la monta con la de la barra. En la copia de
        # transmisión una reactancia de 145 kV en una barra de 138 y condensadores de 11,5 kV en una de 10,5 dejaban la
        # radial de Iberia 0,012 p.u. baja y Dolorespata 0,0145 alta; referidas a la barra, por debajo de 0,001.
        kv = _kv_barra(q, 'bus1')
        propia = _num(q, 'ushnm')
        if q_real is not None and kv and propia and abs(propia / kv - 1.0) > 1e-6:
            q_real *= (kv / propia) ** 2
        # 107:RF-42: con el flujo de DIgSILENT hecho, la compensación es una admitancia fija y su Q en la nominal de la
        # barra es −m:Q/u²: vale para cualquier tipo de filtro. Los dos filtros amortiguados de 3,5.º armónico de
        # Antapacay (tipo 4) daban 11,19 Mvar con una Qact que, a su tensión, son 9,22, y la barra quedaba 0,006 baja.
        medida, u = _num(q, 'm:Qsum:bus1'), _num(_terminal(q, 'bus1'), 'm:u')               # 082:RF-29
        if medida is not None and u and u > 0.05:
            q_real = -medida / u ** 2
        out.append(_sin_vacios({**ident(q), 'tipo': 'compensacion', 'barra': _barra(q, 'bus1'),
                                'kv': kv, 'q_mvar': q_real, **comun,
                                'fuente': fuente(q)}))
    if plan.get('cargas_area'):
        _demanda_del_sistema(app, out, dict(plan['cargas_area']), comun, fuente, ident)
    vistos: dict[str, int] = {}
    for e in out:
        vistos[e['id']] = vistos.get(e['id'], 0) + 1
    # 107 T73: el .pfd de la modificación del área (09-12) trae dos «Series Capacitor» en una red y dos acopladores con
    # el mismo nombre en otra: DIgSILENT los admite. Una rama repetida no une nada (sus extremos son barras con su id),
    # así que la segunda y siguientes llevan «#n» en el orden de la exportación; una barra repetida sí uniría nudos.
    ramas = {i for i, n in vistos.items() if n > 1} - {e['id'] for e in out if e['tipo'] == 'barra'}
    vuelta: dict[str, int] = {}
    for e in out:
        if e['id'] in ramas:
            vuelta[e['id']] = vuelta.get(e['id'], 0) + 1
            if vuelta[e['id']] > 1:
                e['id'] = f"{e['id']}#{vuelta[e['id']]}"
    repetidos = sorted(i for i, n in vistos.items() if n > 1 and i not in ramas)
    if repetidos:
        # Dos elementos con el mismo id unirían en el motor abierto lo que en DIgSILENT está separado (107:RF-25).
        raise ValueError(f'la red exportada repite el id de {len(repetidos)} elementos ({", ".join(repetidos[:10])}): '
                         'el motor abierto uniría elementos distintos')
    return out


def estado(app) -> dict[str, Any]:
    """Lo que un estudio no puede dejar cambiado (el contrato de ``cambios_de_estado``)."""
    caso = app.GetActiveStudyCase()
    etapa = app.GetRecordingStage() if hasattr(app, 'GetRecordingStage') else None
    variaciones = app.GetProjectFolder('scheme')
    return {'demandas': {_id(c): (float(c.plini), float(c.qlini)) for c in _objetos(app, '*.ElmLod')},
            'variaciones': sorted(v.loc_name for v in (variaciones.GetContents('*.IntScheme') if variaciones else [])),
            'hora': getattr(caso, 'iStudyTime', None), 'etapa': getattr(etapa, 'loc_name', None)}


def _ejecutar(app, clase: str) -> dict[str, Any]:
    orden = app.GetFromStudyCase(clase)
    ret = orden.Execute()
    out: dict[str, Any] = {'orden': clase, 'return_code': ret, 'hecho': ret == 0}
    if clase == 'ComLdf' and ret == 0:
        # 107:RF-25: las mismas claves que ``exportar_red``, para emparejar con el motor abierto por id.
        out['tensiones_pu'] = {_id(b): _num(b, 'm:u') for b in _objetos(app, '*.ElmTerm')}
        out['cargabilidad_pct'] = {_id(o): _num(o, 'c:loading') for patron in ('*.ElmLne', '*.ElmTr2', '*.ElmTr3')
                                   for o in _objetos(app, patron)}
    if clase == 'ComRel3' and ret == 0:
        out['indices'] = {k: _num(orden, k) for k in ('c:SAIFI', 'c:SAIDI', 'c:ENS')}
    return out


def estudiar(app, plan: dict, *, cancelado=lambda: False) -> tuple[dict[str, Any], int]:
    """Cada estudio del plan en el caso de cada año; nada queda cambiado (o el informe lo dice y sale con 2).

    086:RF-184: ``cancelado`` (el fichero de cancelación de la web) se mira entre dos años, nunca a mitad de uno: los
    años estudiados se quedan en el informe, que sale con ``cancelado`` y el código 2, y el caso activo se restituye.
    """
    from convertersmartgrid.aplicacion.estudios_red_pf import cambios_de_estado

    pedidos = list(plan.get('estudios') or ESTUDIOS)
    desconocidos = [e for e in pedidos if e not in ESTUDIOS]
    if desconocidos:
        return {'error': f'estudios desconocidos {desconocidos}; los del PIT son {list(ESTUDIOS)}'}, 2
    informe: dict[str, Any] = {'motor': 'digsilent', 'anios': {}, 'cambios': []}
    estudios = app.GetProjectFolder('study')
    casos = {c.loc_name: c for c in (estudios.GetContents('*.IntCase', 1) if estudios else [])}
    previo = app.GetActiveStudyCase()
    antes = estado(app)
    try:
        for anio, nombre in sorted((plan.get('anios') or {}).items()):
            if cancelado():                                                                   # 086:RF-184
                informe['cancelado'] = True
                informe['error'] = f'cancelado antes del año {anio}: el estudio no está completo'
                break
            caso = casos.get(nombre)
            if caso is None:
                informe['anios'][anio] = {'error': f'el proyecto no tiene el caso {nombre!r}'}
                continue
            caso.Activate()
            informe['anios'][anio] = {'caso': nombre, 'estudios': [_ejecutar(app, e) for e in pedidos]}
    finally:
        if previo is not None:
            previo.Activate()
        informe['cambios'] = cambios_de_estado(antes, estado(app))
    if informe['cambios']:
        informe['error'] = 'el estudio dejó cambiado: ' + ', '.join(informe['cambios'])
        return informe, 2
    return informe, 2 if informe.get('cancelado') else 0


def _carpeta(padre, nombre: str):
    """La subcarpeta ``nombre`` de ``padre``, creada si falta (la misma regla que ``tools/pide_pf.py``)."""
    return next((x for x in padre.GetContents('*.IntFolder') if x.loc_name == nombre), None) \
        or padre.CreateObject('IntFolder', nombre)


def _ruta_de_carpetas(raiz, ruta: str):
    for parte in [p for p in str(ruta).split('/') if p]:
        raiz = _carpeta(raiz, parte)
    return raiz


def _variaciones_del_caso(app, todas: dict, quiere: set[str]) -> tuple[list[str], list[str]]:
    """Deja activas en el caso activo justo las variaciones de ``quiere`` entre las del plan; lo que no está en el
    proyecto se nombra (el operador pudo borrarla: aviso, no bloqueo)."""
    del_plan = set(todas)
    activas = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
    for nombre in sorted((activas & del_plan) - quiere):
        todas[nombre].Deactivate()
    for nombre in sorted(quiere - activas):
        if nombre in todas:
            todas[nombre].Activate()
    activas = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
    return sorted(quiere & activas), sorted(quiere - activas)


def _demanda_en_el_escenario(app, cargas: list[dict]) -> dict[str, Any]:
    """107:RF-169: la P y la Q del F-121 de un año en las cargas del modelo, con el escenario del caso activo (la
    potencia de una carga es dato de operación: va al escenario, no a la red). Cada carga por su nombre; la que no está
    se nombra."""
    por_nombre = {str(c.loc_name): c for c in _objetos(app, '*.ElmLod')}
    escritas, sin_carga = 0, []
    for x in cargas:
        c = por_nombre.get(str(x['carga']))
        if c is None:
            sin_carga.append(str(x['carga']))
            continue
        c.plini, c.qlini = float(x['p_mw']), float(x['q_mvar'])
        escritas += 1
    return {'cargas': escritas, 'sin_carga': sin_carga}


def casos_por_anios(app, plan: dict, *, cancelado=lambda: False) -> tuple[dict[str, Any], int]:
    """107:RF-47, RF-50 (107 T64): cada año del estudio en «PIT/Año NN», en casos y en escenarios, con «Sin proyecto»,
    «Cargas nuevas» y «Con proyecto», como ``tools/pide_pf.py`` con ``corto_plazo``.

    ``plan['por_anios']`` es ``por_anio.plan_digsilent_por_anios``: cada año copia el caso de su demanda; «Cargas
    nuevas» y «Con proyecto» llevan las variaciones de las cargas nuevas que entraron hasta él, y «Con proyecto» además
    las de las obras heredadas (la regla de la 030 con la retirada del PIT, ``variaciones_del_anio``); «Sin proyecto»,
    ninguna. Los estudios del plan corren en los tres casos; al terminar, el caso que estaba activo vuelve a estarlo y
    nada de la demanda queda cambiado.

    118:RF-25: la carpeta de cada año es la de ``carpetas_estudio`` («PIT/Año NN», la misma que da ``por_anio``). Un
    caso o escenario del mismo nombre que dejó el conversor para ese año (su marca) se reutiliza, sin rehacerlo ni
    duplicarlo; uno sin la marca es del operador: no se borra, y el estudio se para y lo dice. Antes se borraba todo lo
    que se llamara igual."""
    from casos_pf import _marcar, rol_de
    from convertersmartgrid.adaptadores.pit.por_anio import variaciones_del_anio
    from convertersmartgrid.aplicacion.estudios_red_pf import cambios_de_estado
    from convertersmartgrid.aplicacion.pide_corto_plazo import obras_hasta
    from convertersmartgrid.dominio.carpetas_estudio import carpeta_estudio, marca_del_caso, reutilizacion

    por = plan['por_anios']
    pedidos = list(plan.get('estudios') or ())
    desconocidos = [e for e in pedidos if e not in ESTUDIOS]
    if desconocidos:
        return {'error': f'estudios desconocidos {desconocidos}; los del PIT son {list(ESTUDIOS)}'}, 2
    estudios = app.GetProjectFolder('study')
    escenarios = app.GetProjectFolder('scen', 1)
    origenes = {c.loc_name: c for c in (estudios.GetContents('*.IntCase', 1) if estudios else [])}
    esquema = app.GetProjectFolder('scheme')
    proyecto_v = {v.loc_name: v for v in (esquema.GetContents('*.IntScheme', 1) if esquema else [])}
    obras, nuevas = list(por.get('obras') or ()), list(por.get('cargas_nuevas') or ())
    # 107:RF-169: las obras del .pfd y las aprobadas son red de los tres casos de cada año; su etapa entra por su fecha
    # (la hora del caso), no por estar en la lista.
    vinculantes = {str(v) for v in por.get('vinculantes') or ()}
    del_plan = {n: proyecto_v[n] for n in {o['variacion'] for o in obras} | {c['variacion'] for c in nuevas}
                | vinculantes if n in proyecto_v}
    informe: dict[str, Any] = {'motor': 'digsilent', 'por_anios': [], 'avisos': list(por.get('avisos') or ()),
                               'cambios': []}
    previo = app.GetActiveStudyCase()
    antes = estado(app)
    try:
        for fila in por.get('anios') or ():
            if cancelado():                                                                   # 086:RF-184
                informe['cancelado'] = True
                informe['error'] = f'cancelado antes del año {fila["anio"]}: el estudio no está completo'
                break
            if fila.get('origen_carpeta') is not None:
                # 107:RF-241: un .pfd de fijación repite «2026» en cada carpeta de alternativas; el nombre solo no basta.
                origen = _de_nombre(_ruta_de_carpetas(estudios, str(fila['origen_carpeta']).replace('\\', '/')),
                                    'IntCase', fila['origen'])
            else:
                origen = origenes.get(fila['origen'])
            if origen is None:
                informe['por_anios'].append({'anio': fila['anio'], 'error': f'el proyecto no tiene el caso '
                                                                            f'{fila["origen"]!r}'})
                continue
            # 118:RF-25: la carpeta del año, de la regla única; la del plan solo si no trae el año relativo.
            destino = carpeta_estudio('pit', 'por_anios', fila['relativo']) if fila.get('relativo') is not None \
                else None
            carpeta = destino.ruta_casos if destino is not None else fila['carpeta']
            en_casos = _ruta_de_carpetas(estudios, carpeta)
            en_esc = _ruta_de_carpetas(escenarios, carpeta) if escenarios is not None else None
            de_cargas = set(obras_hasta(nuevas, fila['anio']))
            vinc = vinculantes & set(del_plan)
            quiere = {'sin': set(vinc), 'cargas': de_cargas | vinc,
                      'con': de_cargas | vinc | set(variaciones_del_anio(obras, fila['anio']))}
            relativo = int(fila['relativo'] if fila.get('relativo') is not None else fila['anio'])
            # Qué hay ya en la carpeta del año, decidido para los tres casos antes de crear ninguno.
            previos = {}
            for rol, nombre in por['casos'].items():
                marca = marca_del_caso('pit', 'por_anios', relativo, rol)
                existente = next((x for x in en_casos.GetContents('*.IntCase') if x.loc_name == nombre), None)
                esc_existente = next((x for x in en_esc.GetContents('*.IntScenario') if x.loc_name == nombre),
                                     None) if en_esc is not None else None
                if reutilizacion(rol_de(existente) if existente is not None else None, marca,
                                 existe=existente is not None) == 'del_operador':
                    raise _DelOperador(f'el caso «{carpeta}/{nombre}» ya existe y no lleva la marca del conversor: es '
                                       'del operador y no se borra; renómbrelo o muévalo y vuelva a lanzar')
                if reutilizacion(rol_de(esc_existente) if esc_existente is not None else None, marca,
                                 existe=esc_existente is not None) == 'del_operador':
                    raise _DelOperador(f'el escenario «{carpeta}/{nombre}» ya existe y no lleva la marca del '
                                       'conversor: es del operador y no se borra; renómbrelo o muévalo y vuelva a '
                                       'lanzar')
                previos[rol] = (marca, existente, esc_existente)
            casos = {}
            for rol, nombre in por['casos'].items():
                marca, existente, esc_existente = previos[rol]
                origen.Activate()
                esc_origen = app.GetActiveScenario()
                # Del conversor y ya hecho: se reutiliza, sin duplicar (030:RF-5); si no, copia del caso de la demanda.
                caso = existente if existente is not None else en_casos.AddCopy(origen, nombre)
                _marcar(caso, marca)
                caso.Activate()
                if fila.get('instante') is not None:
                    # 107:RF-169: la hora del caso es el 1 de enero de su año: ve las etapas que entran hasta ese año
                    # (las del .pfd y las del plan, por su fecha) y ninguna posterior.
                    caso.iStudyTime = int(fila['instante'])
                aplicadas, sin_aplicar = _variaciones_del_caso(app, del_plan, quiere[rol])
                ruta = f'{carpeta}/{nombre}'
                d = {'caso': ruta, 'escenario': None, 'variaciones': aplicadas, 'sin_aplicar': sin_aplicar,
                     'obras': sorted(o['obra'] for o in obras if o['variacion'] in aplicadas),
                     'reutilizado': existente is not None}
                if en_esc is not None:
                    actual = app.GetActiveScenario()
                    if actual is not None:
                        actual.Deactivate()
                    if esc_existente is not None:
                        esc = esc_existente
                    else:
                        esc = en_esc.AddCopy(esc_origen, nombre) if esc_origen is not None \
                            else en_esc.CreateObject('IntScenario', nombre)
                    _marcar(esc, marca)
                    esc.Activate()
                    if fila.get('cargas'):
                        d['demanda'] = _demanda_en_el_escenario(app, fila['cargas'])        # 107:RF-169
                    if fila.get('cargas') or esc_existente is None:
                        traslados = _trasladar_demanda(app, plan, {str(x['carga']) for x in fila['cargas']}
                                                       if fila.get('cargas') else None)
                        if traslados:
                            d['traslados'] = traslados
                    esc.Save()
                    d['escenario'] = ruta
                elif fila.get('cargas'):
                    # Sin escenario, la P y la Q irían a los datos de red y cambiarían la demanda de todos los casos.
                    d['demanda'] = {'error': 'el proyecto no tiene escenarios: la demanda del F-121 no se escribe'}
                if pedidos:
                    d['estudios'] = [_ejecutar(app, e) for e in pedidos]
                casos[rol] = d
            informe['por_anios'].append({'anio': fila['anio'], 'relativo': fila['relativo'],
                                         'carpeta': carpeta, 'origen': fila['origen'], 'casos': casos})
    except _DelOperador as exc:
        informe['error'] = str(exc)
    finally:
        if previo is not None:
            previo.Activate()
        informe['cambios'] = cambios_de_estado(antes, estado(app))
    if informe['cambios']:
        informe['error'] = '; '.join(x for x in (informe.get('error'),
                                                 'el estudio dejó cambiado: ' + ', '.join(informe['cambios'])) if x)
        return informe, 2
    return informe, 2 if informe.get('cancelado') or informe.get('error') else 0


class _DelOperador(Exception):
    """118:RF-25: en la carpeta del año hay un caso o escenario del operador con el nombre de uno del conversor."""


# --------------------------------------------------------------------------- 107:RF-161 a RF-176: el PIT sobre un .pfd
#: La marca que deja la copia de trabajo en ``desc``: no es un ``.pfd`` importado (``pfd_diagnostico.MARCA``) y así la
#: reutilización por huella de 004:RF-82 nunca la toma por el modelo original.
MARCA_COPIA = 'CSG_PIT_COPIA:'


def _modulo_pfd():
    """``tools/pfd_diagnostico.py``, el guion que importa y marca los ``.pfd`` (004:RF-81): sus marcas y su carpeta."""
    import importlib
    import sys

    # Corrido por el servidor, la carpeta del guion ya está en ``sys.path``; cargado como módulo (pruebas), no.
    carpeta = str(Path(__file__).resolve().parent)
    if carpeta not in sys.path:
        sys.path.append(carpeta)
    return importlib.import_module('pfd_diagnostico')


def listar_carpeta(app, plan: dict) -> tuple[dict[str, Any], int]:
    """107:RF-174: los modelos ya importados en la carpeta del PIT (``plan['folder']``), con su huella y su fichero
    (la marca de ``pfd_diagnostico``), y las copias de trabajo aparte. No activa ni cambia nada."""
    from convertersmartgrid.adaptadores.carpeta_pf import asegurar_carpeta, proyectos_de

    pfd = _modulo_pfd()
    destino = asegurar_carpeta(app.GetCurrentUser(), str(plan['folder']))
    modelos, copias = [], []
    for ruta, prj in proyectos_de(destino):
        marca = pfd.marca_de(prj)
        desc = getattr(prj, 'desc', None)
        lineas = desc if isinstance(desc, (list, tuple)) else [desc] if desc else []
        copia = next((x for x in lineas if isinstance(x, str) and x.startswith(MARCA_COPIA)), None)
        if copia is not None:
            copias.append({'proyecto': str(prj.loc_name), 'ruta': ruta, **json.loads(copia[len(MARCA_COPIA):])})
        elif marca:
            modelos.append({'proyecto': str(prj.loc_name), 'ruta': ruta, 'sha256': marca.get('sha256'),
                            'fichero': marca.get('fichero'), 'importado': marca.get('importado'),
                            'anterior': bool(marca.get('anterior'))})
        else:
            modelos.append({'proyecto': str(prj.loc_name), 'ruta': ruta, 'sha256': None, 'fichero': None})
    return {'carpeta': str(plan['folder']), 'modelos': modelos, 'copias': copias}, 0


def copiar_proyecto(app, plan: dict) -> dict[str, Any]:
    """107:RF-165, RF-174: la copia de trabajo del modelo ``plan['copiar_de']`` en su misma carpeta, con el nombre
    libre de ``plan['project']``. El modelo no se activa ni se toca; la copia lleva la marca de copia y no la del
    ``.pfd``. Devuelve el nombre de la copia."""
    from convertersmartgrid.adaptadores.carpeta_pf import asegurar_carpeta, nombre_libre, proyectos_de

    destino = asegurar_carpeta(app.GetCurrentUser(), str(plan['folder']))
    origen = next((p for _r, p in proyectos_de(destino) if str(p.loc_name) == str(plan['copiar_de'])), None)
    if origen is None:
        raise ValueError(f'la carpeta {plan["folder"]!r} no tiene el modelo {plan["copiar_de"]!r}')
    activo = app.GetActiveProject()
    if activo is not None and activo.GetFullName() == origen.GetFullName():
        origen.Deactivate()                                   # un proyecto activo no se copia entero
    nombre = nombre_libre(destino, str(plan['project']))
    copia = destino.AddCopy(origen, nombre)
    if copia is None:
        raise ValueError(f'DIgSILENT no dejó copiar {plan["copiar_de"]!r}')
    if str(copia.loc_name) != nombre:
        copia.loc_name = nombre
    # 107:RF-240: el nombre que DIgSILENT dejó, no el pedido: es el que se activa, se lee y se borra después.
    nombre = str(copia.loc_name)
    pfd = _modulo_pfd()
    desc = getattr(copia, 'desc', None)
    lineas = [x for x in (desc if isinstance(desc, (list, tuple)) else [desc] if desc else [])
              if not (isinstance(x, str) and x.startswith((pfd.MARCA, MARCA_COPIA)))]
    copia.desc = lineas + [MARCA_COPIA + json.dumps({'de': str(plan['copiar_de']), 'periodo': plan.get('periodo')},
                                                    sort_keys=True, ensure_ascii=False)]
    return {'copia': nombre, 'de': str(plan['copiar_de'])}


def borrar_copia(app, plan: dict, nombre: str) -> dict[str, Any]:
    """107:RF-165: borra la copia de trabajo ``nombre`` de la carpeta del PIT al terminar una lectura. Solo un proyecto
    con la marca de copia: un modelo importado o del operador nunca se borra desde aquí."""
    from convertersmartgrid.adaptadores.carpeta_pf import asegurar_carpeta, proyectos_de

    destino = asegurar_carpeta(app.GetCurrentUser(), str(plan['folder']))
    prj = next((p for _r, p in proyectos_de(destino) if str(p.loc_name) == nombre), None)
    if prj is None:
        return {'borrada': False, 'motivo': 'no está'}
    desc = getattr(prj, 'desc', None)
    lineas = desc if isinstance(desc, (list, tuple)) else [desc] if desc else []
    if not any(isinstance(x, str) and x.startswith(MARCA_COPIA) for x in lineas):
        return {'borrada': False, 'motivo': 'no lleva la marca de copia: no se borra'}
    activo = app.GetActiveProject()
    if activo is not None and activo.GetFullName() == prj.GetFullName():
        prj.Deactivate()
    prj.Delete()
    return {'borrada': True}


def _red_de(obj):
    """El ``ElmNet`` del que cuelga ``obj``: ahí se crea lo nuevo que se conecta a él."""
    while obj is not None and obj.GetClassName() != 'ElmNet':
        obj = obj.GetParent()
    return obj


def _por_id(app) -> dict[str, Any]:
    """Los elementos del proyecto activo por su id de ``exportar_red`` (107:RF-25): las altas y bajas de una obra los
    nombran así."""
    out = {}
    for patron in ('*.ElmTerm', '*.ElmLne', '*.ElmTr2', '*.ElmTr3', '*.ElmShnt', '*.ElmCoup', '*.ElmScap', '*.ElmSind'):
        for o in _objetos(app, patron):
            out.setdefault(_id(o), o)
    return out


def _faltan(e: dict, campos: tuple[str, ...]) -> list[str]:
    return [c for c in campos if e.get(c) in (None, '')]


def _cubiculo(barra, nombre: str):
    return barra.CreateObject('StaCubic', nombre[:40])


def _conectar(elemento, lado: str, cub) -> None:
    setattr(elemento, lado, cub)
    try:
        cub.obj_id = elemento                # en DIgSILENT lo deriva la conexión; el doble lo necesita
    except (AttributeError, TypeError, RuntimeError):
        pass                                 # en DIgSILENT ``obj_id`` del cubículo es de solo lectura


def _crear_alta(app, e: dict, por_id: dict, tipos) -> tuple[Any, str | None]:
    """107:RF-168: un elemento de una obra nueva con los parámetros del contrato ``RedArea`` (el mismo que exporta
    ``exportar_red``): barra, línea, transformador de dos devanados o compensación. Lo que falta no se supone: el
    elemento no se crea y el motivo lo dice."""
    tipo = str(e.get('tipo'))
    nombre = str(e.get('nombre') or str(e.get('id')).split('/')[-1].split('.')[0])[:40]
    if tipo == 'barra':
        faltan = _faltan(e, ('kv',))
        vecina = por_id.get(str(e.get('junto_a') or ''))
        red = _red_de(vecina) if vecina is not None else next(iter(_objetos(app, '*.ElmNet')), None)
        if faltan or red is None:
            return None, f'faltan {faltan or ["la red donde va"]}'
        b = red.CreateObject('ElmTerm', nombre)
        b.uknom = float(e['kv'])
        return b, None
    if tipo == 'linea':
        faltan = _faltan(e, ('desde', 'hasta', 'longitud_km', 'r_ohm_per_km', 'x_ohm_per_km'))
        extremos = [por_id.get(str(e.get(k))) for k in ('desde', 'hasta')]
        if faltan or None in extremos:
            return None, f'faltan {faltan or ["un extremo en el proyecto"]}'
        t = tipos.CreateObject('TypLne', f'PIT_{nombre}'[:40])
        for attr, campo in (('uline', 'kv'), ('rline', 'r_ohm_per_km'), ('xline', 'x_ohm_per_km'),
                            ('sline', 'max_i_ka'), ('frnom', 'f_hz')):
            if e.get(campo) not in (None, ''):
                setattr(t, attr, float(e[campo]))
        if e.get('c_nf_per_km') not in (None, ''):
            t.cline = float(e['c_nf_per_km']) / 1000.0        # µF/km, la unidad por defecto de ``cline``
        ln = _red_de(extremos[0]).CreateObject('ElmLne', nombre)
        ln.typ_id, ln.dline, ln.nlnum = t, float(e['longitud_km']), int(e.get('paralelo') or 1)
        for lado, barra in (('bus1', extremos[0]), ('bus2', extremos[1])):
            _conectar(ln, lado, _cubiculo(barra, f'{lado}_{nombre}'))
        return ln, None
    if tipo == 'trafo2':
        faltan = _faltan(e, ('hv', 'lv', 'sn_mva', 'vn_hv_kv', 'vn_lv_kv', 'vk_percent'))
        extremos = [por_id.get(str(e.get(k))) for k in ('hv', 'lv')]
        if faltan or None in extremos:
            return None, f'faltan {faltan or ["un lado en el proyecto"]}'
        t = tipos.CreateObject('TypTr2', f'PIT_{nombre}'[:40])
        t.strn, t.utrn_h, t.utrn_l, t.uktr = (float(e[k]) for k in ('sn_mva', 'vn_hv_kv', 'vn_lv_kv', 'vk_percent'))
        if e.get('vkr_percent') not in (None, ''):
            t.pcutr = float(e['vkr_percent']) * float(e['sn_mva']) * 10.0     # kW: vkr % de Sn (_pct_cobre al revés)
        for attr, campo in (('pfe', 'pfe_kw'), ('curmg', 'i0_percent')):
            if e.get(campo) not in (None, ''):
                setattr(t, attr, float(e[campo]))
        tr = _red_de(extremos[0]).CreateObject('ElmTr2', nombre)
        tr.typ_id, tr.ntnum = t, int(e.get('paralelo') or 1)
        for lado, barra in (('bushv', extremos[0]), ('buslv', extremos[1])):
            _conectar(tr, lado, _cubiculo(barra, f'{lado}_{nombre}'))
        return tr, None
    if tipo == 'compensacion':
        faltan = _faltan(e, ('barra', 'q_mvar'))
        barra = por_id.get(str(e.get('barra')))
        if faltan or barra is None:
            return None, f'faltan {faltan or ["su barra en el proyecto"]}'
        q = float(e['q_mvar'])
        sh = _red_de(barra).CreateObject('ElmShnt', nombre)
        sh.ushnm = float(e.get('kv') or _num(barra, 'uknom') or 0.0)
        # 107:RF-27: shtype 1 es la reactancia (R-L), 2 el condensador (C), como los lee ``exportar_red``.
        if q >= 0:
            sh.shtype, sh.qcapn = 2, q
        else:
            sh.shtype, sh.qrean = 1, -q
        _conectar(sh, 'bus1', _cubiculo(barra, f'bus1_{nombre}'))
        return sh, None
    if tipo == 'traslado':
        # 107:RF-292: la carga de la SET nueva nace en cero; :func:`_trasladar_demanda` le da su parte en cada caso.
        faltan = _faltan(e, ('desde', 'hasta', 'fraccion'))
        extremos = [por_id.get(str(e.get(k))) for k in ('desde', 'hasta')]
        if faltan or None in extremos:
            return None, f'faltan {faltan or ["una de sus barras en el proyecto"]}'
        c = _red_de(extremos[1]).CreateObject('ElmLod', nombre)
        c.plini = c.qlini = 0.0
        _conectar(c, 'bus1', _cubiculo(extremos[1], f'bus1_{nombre}'))
        return c, None
    return None, f'el conversor no construye todavía la clase «{tipo}»'


def _trasladar_demanda(app, plan: dict, escritas: set[str] | None) -> list[dict[str, Any]]:
    """107:RF-292: en el caso activo, la parte de la demanda que toma cada SET nueva pasa de las cargas de su barra a la
    de la SET. Solo donde la variación de la obra está activa (su carga existe en la red) y solo con las cargas recién
    escritas (``escritas``; ``None``, todas las del caso recién copiado): repetirlo sobre una ya rebajada la bajaría dos
    veces."""
    traslados = [c['elemento'] for o in plan.get('obras_pfd') or () for c in o.get('cambios') or ()
                 if c.get('accion') == 'alta' and (c.get('elemento') or {}).get('tipo') == 'traslado']
    if not traslados:
        return []
    cargas = _objetos(app, '*.ElmLod')
    por_nombre = {str(c.loc_name): c for c in cargas}
    hechos = []
    for t in traslados:
        nueva = por_nombre.get(str(t.get('nombre'))[:40])      # como lo recorta :func:`_crear_alta`
        if nueva is None:
            continue
        f, p, q = float(t['fraccion']), 0.0, 0.0
        for c in cargas:
            if c is nueva or _barra(c, 'bus1') != str(t['desde']) or (
                    escritas is not None and str(c.loc_name) not in escritas):
                continue
            p, q = p + f * float(c.plini), q + f * float(c.qlini)
            c.plini, c.qlini = (1 - f) * float(c.plini), (1 - f) * float(c.qlini)
        nueva.plini, nueva.qlini = p, q
        hechos.append({'carga': str(t['nombre']), 'desde': str(t['desde']), 'p_mw': p, 'q_mvar': q})
    return hechos


def _variacion_con_fecha(app, carpeta, nombre: str, etapa: str, instante: int):
    """107:RF-166: la variación ``nombre`` con su etapa ``etapa`` activada en ``instante``, grabando. Como
    ``cargas_pf.crear_variacion`` pero con la fecha del año de la obra: ``NewStage(…, 1)`` activa la variación y lleva
    la hora del caso a la etapa; con otras etapas de la misma fecha activas DIgSILENT puede no dejarla grabando (manual
    de PF 2024, 16.5), así que se apartan las demás mientras graba."""
    variacion = carpeta.CreateObject('IntScheme', nombre)
    if variacion is None:
        raise RuntimeError(f'no se pudo crear la variación {nombre}')
    variacion.NewStage(etapa, int(instante), 1)
    st = next((s for s in variacion.GetContents('*.IntSstage') if s.loc_name == etapa), None)
    if st is None:
        raise RuntimeError(f'DIgSILENT no creó la etapa {etapa} de {nombre}')
    if int(getattr(st, 'tAcTime', 0) or 0) != int(instante):
        st.tAcTime = int(instante)
    grabando = app.GetRecordingStage()
    if grabando is None or grabando.GetFullName() != st.GetFullName():
        st.Activate(1)
    grabando = app.GetRecordingStage()
    if grabando is None or grabando.GetFullName() != st.GetFullName():
        variacion.Deactivate()
        variacion.Delete()
        raise RuntimeError(f'la etapa {etapa} de {nombre} no quedó grabando: no se escribe nada')
    return variacion, st


def _relectura(app, nombres: set[str]) -> dict[str, list[dict[str, Any]]]:
    """107:RF-170: las etapas de cada variación de ``nombres`` con su fecha, releídas del proyecto."""
    carpeta = app.GetProjectFolder('scheme')
    out = {}
    for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []):
        if v.loc_name in nombres:
            out[v.loc_name] = sorted(({'etapa': s.loc_name, 'instante': int(getattr(s, 'tAcTime', 0) or 0)}
                                      for s in v.GetContents('*.IntSstage')), key=lambda x: (x['instante'], x['etapa']))
    return out


def construir_obras(app, plan: dict, *, cancelado=lambda: False) -> dict[str, Any]:
    """107:RF-166 a RF-168: cada obra de ``plan['obras_pfd']`` como una variación con una etapa en su fecha, con sus
    altas y sus bajas grabadas en ella. Una obra que ya está (variación con su nombre y etapa con su fecha) no se repite.
    La hora del caso y las variaciones activas vuelven a como estaban; cada variación nueva queda inactiva hasta que un
    caso por año la active."""
    carpeta = app.GetProjectFolder('scheme', 1)
    if carpeta is None:
        raise RuntimeError('el proyecto no tiene carpeta de variaciones')
    caso = app.GetActiveStudyCase()
    hora = getattr(caso, 'iStudyTime', None)
    activas = list(app.GetActiveNetworkVariations() or [])
    tipos = app.GetProjectFolder('equip', 1)
    filas = []
    try:
        for v in reversed(activas):                       # graba la obra sola, sin empates de fecha (16.5)
            v.Deactivate()
        for o in sorted(plan.get('obras_pfd') or (), key=lambda x: (int(x['instante']), str(x['variacion']))):
            if cancelado():                                                               # 086:RF-184
                filas.append({'obra': o['obra'], 'variacion': o['variacion'], 'estado': 'cancelada'})
                continue
            # 107:RF-181: la obra va en la carpeta de su plan (como en el .pfd de referencia, «… PI 2021-2025»). Si ya
            # está, es en esa carpeta: la fijación real repite nombres de variación entre «Alternativa 1» y
            # «Alternativa 2», y buscarla en todo el proyecto daba por hecha la de la otra alternativa.
            destino = _ruta_de_carpetas(carpeta, str(o.get('carpeta') or '').replace('\\', '/'))
            previa = next((v for v in destino.GetContents('*.IntScheme') if v.loc_name == o['variacion']), None)
            if previa is not None:
                etapas = {s.loc_name: int(getattr(s, 'tAcTime', 0) or 0) for s in previa.GetContents('*.IntSstage')}
                estado = 'existente' if etapas.get(o['etapa']) == int(o['instante']) else 'otra_fecha'
                filas.append({'obra': o['obra'], 'variacion': o['variacion'], 'estado': estado,
                              'etapas': etapas, 'sin_construir': []})
                continue
            variacion, etapa = _variacion_con_fecha(app, destino, o['variacion'], o['etapa'], int(o['instante']))
            for extra in o.get('etapas_extra') or ():
                # 107:RF-181: las demás etapas de la variación de referencia, con su fecha (la reprogramación).
                variacion.NewStage(str(extra['etapa']), int(extra['instante']), 0)
                otra = next((s for s in variacion.GetContents('*.IntSstage') if s.loc_name == extra['etapa']), None)
                if otra is not None and int(getattr(otra, 'tAcTime', 0) or 0) != int(extra['instante']):
                    otra.tAcTime = int(extra['instante'])
            if o.get('costo') not in (None, ''):
                etapa.InvCosts = float(o['costo'])         # «Investment costs» de la etapa (IntSstage)
            if o.get('descripcion'):
                etapa.desc = [str(o['descripcion'])]
            por_id = _por_id(app)
            hechos, sin, solo_costo = [], [], []
            for c in o.get('cambios') or ():
                e = c.get('elemento')
                if c.get('accion') == 'baja':
                    obj = por_id.get(str(e.get('id') if isinstance(e, dict) else e))
                    if obj is None:
                        sin.append({'id': str(e), 'motivo': 'no está en el proyecto'})
                    else:
                        obj.Delete()                       # grabado como «Delete Object» (IntSdel) de la etapa
                        hechos.append(str(e))
                elif c.get('accion') == 'alta' and isinstance(e, dict) and e.get('tipo') == 'celda':
                    solo_costo.append(str(e.get('id')))    # 107:RF-292: sin parámetros eléctricos, no hay qué construir
                elif c.get('accion') == 'alta' and isinstance(e, dict):
                    obj, motivo = _crear_alta(app, e, por_id, tipos)
                    if obj is None:
                        sin.append({'id': str(e.get('id')), 'motivo': motivo})
                    else:
                        por_id[str(e.get('id'))] = obj     # una línea de la misma obra puede ir a esta barra
                        hechos.append(str(e.get('id')))
                else:
                    sin.append({'id': str(e), 'motivo': f'acción {c.get("accion")!r}: las obras dan altas y bajas'})
            variacion.Deactivate()
            filas.append({'obra': o['obra'], 'variacion': o['variacion'], 'etapa': o['etapa'],
                          'instante': int(o['instante']), 'estado': 'creada', 'construidos': hechos,
                          'sin_construir': sin, **({'solo_costo': solo_costo} if solo_costo else {})})
    finally:
        for v in activas:
            v.Activate()
        if caso is not None and hora is not None and getattr(caso, 'iStudyTime', None) != hora:
            caso.iStudyTime = hora                         # NewStage lleva la hora del caso a la etapa
    nombres = {str(o['variacion']) for o in plan.get('obras_pfd') or ()}
    return {'obras': filas, 'relectura': _relectura(app, nombres | set((plan.get('por_anios') or {}).get('vinculantes')
                                                                        or ()))}


def _de_nombre(carpeta, clase: str, nombre: str):
    return next((x for x in carpeta.GetContents(f'*.{clase}') if x.loc_name == nombre), None)


def reproducir_estructura(app, plan: dict, *, cancelado=lambda: False) -> tuple[dict[str, Any], int]:
    """107:RF-181: la organización del ``.pfd`` de referencia sobre la copia de trabajo (``estructura_pfd.
    plan_de_reproduccion``): cada caso en su carpeta con su fecha de estudio y un escenario de su nombre en la carpeta
    de escenarios que le toca, copiados del caso activo (la red y la demanda del ``.pfd`` cargado), y en las carpetas que
    llevan el F-121, la P (y la Q si se da) de cada carga en el escenario. Un caso que ya estaba se renueva sin duplicar.
    Las variaciones de las obras ya están creadas por :func:`construir_obras`: cada caso las ve por su fecha. Al final,
    107:RF-182, la estructura se relee con el diagnóstico de ``tools/pfd_diagnostico.py`` para compararla con la de
    referencia."""
    est = plan['estructura']
    estudios = app.GetProjectFolder('study')
    escenarios = app.GetProjectFolder('scen', 1)
    if est.get('caso_origen'):
        _activar_caso(app, est['caso_origen'])                                   # 107:RF-244
    previo = app.GetActiveStudyCase()
    if previo is None:
        return {'error': 'el proyecto no tiene un caso activo del que copiar la red'}, 2
    esc_previo = app.GetActiveScenario()
    informe: dict[str, Any] = {'casos': [], 'sin_carga': {}}
    try:
        for fila in est.get('casos') or ():
            if cancelado():                                                                   # 086:RF-184
                informe['cancelado'] = True
                informe['error'] = f'cancelado antes del caso {fila["carpeta"]}\\{fila["caso"]}'
                break
            en_casos = _ruta_de_carpetas(estudios, str(fila['carpeta']).replace('\\', '/'))
            viejo = _de_nombre(en_casos, 'IntCase', fila['caso'])
            if fila.get('conservar'):
                informe['casos'].append(_demanda_en_el_caso_propio(app, viejo, fila, informe['sin_carga'], plan))
                continue
            if viejo is not None and viejo.GetFullName() != previo.GetFullName():
                viejo.Delete()                                                  # se renueva, sin duplicar
            previo.Activate()
            caso = en_casos.AddCopy(previo, fila['caso'])
            caso.Activate()
            caso.iStudyTime = int(fila['instante'])
            d = {'carpeta': fila['carpeta'], 'caso': fila['caso'], 'anio': fila['anio'], 'escenario': None}
            if escenarios is not None:
                en_esc = _ruta_de_carpetas(escenarios, str(fila.get('carpeta_escenario') or '').replace('\\', '/'))
                viejo = _de_nombre(en_esc, 'IntScenario', fila['escenario'])
                if viejo is not None:
                    viejo.Delete()
                actual = app.GetActiveScenario()
                if actual is not None:
                    actual.Deactivate()
                esc = en_esc.AddCopy(esc_previo, fila['escenario']) if esc_previo is not None \
                    else en_esc.CreateObject('IntScenario', fila['escenario'])
                esc.Activate()
                if fila.get('cargas'):
                    cargas = [{**x, 'q_mvar': x.get('q_mvar')} for x in fila['cargas']]
                    d['demanda'] = _demanda_en_el_escenario_p(app, cargas)
                    for nombre in d['demanda']['sin_carga']:
                        informe['sin_carga'].setdefault(nombre, []).append(fila['caso'])
                traslados = _trasladar_demanda(app, plan, {str(x['carga']) for x in fila['cargas']}
                                               if fila.get('cargas') else None)
                if traslados:
                    d['traslados'] = traslados
                esc.Save()
                d['escenario'] = fila['escenario']
            elif fila.get('cargas'):
                d['demanda'] = {'error': 'el proyecto no tiene escenarios: la demanda del F-121 no se escribe'}
            informe['casos'].append(d)
    finally:
        previo.Activate()
    if plan.get('releer', True):
        prj = app.GetActiveProject()
        informe['diagnostico'] = {'esquema': 'csg-pfd-diagnostico-v1',
                                  'proyectos': [_modulo_pfd().diagnosticar(app, prj)]}
    return informe, 2 if informe.get('cancelado') else 0


def _demanda_en_el_caso_propio(app, caso, fila: dict, sin_carga: dict, plan: dict) -> dict[str, Any]:
    """107:RF-187: el caso de la copia del vigente se queda con sus variaciones, su fecha y su escenario; solo cambia la P
    de sus cargas, la del F-121. Rehacerlo desde el caso activo daba a los 80 casos de la fijación real las variaciones
    de uno solo, cuando el original tiene 29 conjuntos distintos. Un caso o un escenario que no está se dice."""
    d = {'carpeta': fila['carpeta'], 'caso': fila['caso'], 'anio': fila['anio'], 'escenario': None, 'conservado': True}
    if caso is None:
        return {**d, 'error': 'el caso no está en la copia del vigente'}
    caso.Activate()
    esc = app.GetActiveScenario()
    if esc is None:
        return {**d, 'error': 'el caso no tiene escenario: la demanda del F-121 no se escribe en los datos de red'}
    d['escenario'] = esc.loc_name
    if fila.get('cargas'):
        d['demanda'] = _demanda_en_el_escenario_p(app, fila['cargas'])
        for nombre in d['demanda']['sin_carga']:
            sin_carga.setdefault(nombre, []).append(fila['caso'])
        traslados = _trasladar_demanda(app, plan, {str(x['carga']) for x in fila['cargas']})
        if traslados:
            d['traslados'] = traslados
        esc.Save()
    return d


def _demanda_en_el_escenario_p(app, cargas: list[dict]) -> dict[str, Any]:
    """Como :func:`_demanda_en_el_escenario`, pero la Q solo si viene: sin factor de potencia, la del modelo se queda."""
    por_nombre = {str(c.loc_name): c for c in _objetos(app, '*.ElmLod')}
    escritas, sin_carga = 0, []
    for x in cargas:
        c = por_nombre.get(str(x['carga']))
        if c is None:
            sin_carga.append(str(x['carga']))
            continue
        c.plini = float(x['p_mw'])
        if x.get('q_mvar') is not None:
            c.qlini = float(x['q_mvar'])
        escritas += 1
    return {'cargas': escritas, 'sin_carga': sin_carga}


def exportar_pfd(app, plan: dict) -> dict[str, Any]:
    """107:RF-171: el proyecto activo a un ``.pfd`` (``ComPfdexport``: ``g_objects`` «Objects» y ``g_file`` «PFD file»
    en la ayuda de PowerFactory 2024, ``localisation/<idioma>/data.db``). DIgSILENT no exporta un proyecto activo
    («Exporting an active project is not possible»): se desactiva, se exporta y se vuelve a activar."""
    prj = app.GetActiveProject()
    destino = Path(str(plan['exportar_pfd']))
    destino.parent.mkdir(parents=True, exist_ok=True)
    out: dict[str, Any] = {'fichero': str(destino)}
    com = app.GetCurrentUser().CreateObject('ComPfdexport', 'CSG_pit_pfd')
    if com is None:
        return {**out, 'error': 'DIgSILENT no dejó crear el comando ComPfdexport'}
    try:
        prj.Deactivate()
        com.g_objects = [prj]
        com.g_file = str(destino)
        rc = com.Execute()
    finally:
        try:
            com.Delete()
        except Exception as exc:  # noqa: BLE001 - un comando que queda en el usuario no estorba; se dice
            out['aviso'] = f'no se pudo borrar el comando de exportación: {exc}'
        prj.Activate()
    out['return_code'] = rc
    if rc not in (None, 0) or not destino.is_file():
        out['error'] = f'ComPfdexport.Execute() devolvió {rc} y {"no " if not destino.is_file() else ""}dejó el fichero'
    else:
        import hashlib
        out['sha256'] = hashlib.sha256(destino.read_bytes()).hexdigest()
    return out


def quitar_variaciones(app, plan: dict) -> dict[str, Any]:
    """107:RF-187: borra de la copia activa las variaciones del plan que se va a construir (``plan['quitar_variaciones']``:
    ``{carpeta, variacion}`` con la carpeta bajo la de variaciones, como en ``estructura_pfd``), para que el conversor
    las cree desde el F-100 y se compare lo creado con el original. Solo en un proyecto con la marca de copia: el
    original de la carpeta del PIT es del usuario y no se toca."""
    prj = app.GetActiveProject()
    desc = getattr(prj, 'desc', None) if prj is not None else None
    lineas = desc if isinstance(desc, (list, tuple)) else [desc] if desc else []
    if not any(isinstance(x, str) and x.startswith(MARCA_COPIA) for x in lineas):
        return {'error': 'el proyecto activo no es una copia de trabajo del conversor: no se quita ninguna variación'}
    pfd = _modulo_pfd()
    pedidas = {(str(q.get('carpeta') or '').replace('/', '\\'), str(q['variacion']))
               for q in plan['quitar_variaciones']}
    quitadas, vistas = [], set()
    for v in pfd.variaciones_del_proyecto(prj):
        ruta = [p.rsplit('.', 1)[0] for p in str(v.GetFullName()).split('\\') if p]
        carpeta = ruta[:-1]
        # La carpeta como la lee estructura_pfd: lo que cuelga de la carpeta «Variations» (o del principio).
        for i, p in enumerate(carpeta):
            if p == 'Variations':
                carpeta = carpeta[i + 1:]
                break
        clave = ('\\'.join(carpeta), str(v.loc_name))
        if clave in pedidas:
            v.Delete()
            quitadas.append({'carpeta': clave[0], 'variacion': clave[1]})
            vistas.add(clave)
    return {'quitadas': quitadas,
            'no_encontradas': [{'carpeta': c, 'variacion': n} for c, n in sorted(pedidas - vistas)]}


#: 107:RF-61, T73: el ``ComShc`` propio del PIT, creado en el caso activo de la copia y borrado al terminar; con IEC 60909
#: (``iopt_mde`` 1), corriente máxima (``iopt_cur`` 0), trifásico (``iopt_shc`` «3psc») y en todas las barras.
NOMBRE_SHC = 'CSG_cortocircuito_pit'
OPCIONES_SHC = {'iopt_mde': 1, 'iopt_cur': 0, 'iopt_shc': '3psc', 'iopt_allbus': 1}


def _contribuciones(app, orden, barras, pedidas) -> dict[str, Any]:
    """107:RF-238, T73: con una falla sola en cada barra pedida (``iopt_allbus`` 0 y ``shcobj``), la Ik″ que da cada
    máquina síncrona y cada generador estático en su borne (``m:Ikss:bus1``). Con ella se ve cómo trata ``ComShc`` cada
    clase de máquina, en vez de suponerlo: el 21-12 los generadores estáticos de la copia de transmisión sumaban 10 GW y
    el motor abierto daba, sin ellos, la mitad de la Ik″ de DIgSILENT y, con ellos, 1,4 veces en el sur."""
    por_id = {_id(b): b for b in barras}
    maquinas = [m for patron in ('*.ElmSym', '*.ElmGenstat') for m in _objetos(app, patron)
                if not _fuera_de_servicio(m)]
    salida: dict[str, Any] = {}
    for barra in pedidas:
        objeto = por_id.get(str(barra))
        if objeto is None:
            salida[str(barra)] = {'error': 'barra no encontrada en la copia'}
            continue
        orden.iopt_allbus = 0
        orden.shcobj = objeto
        rc = orden.Execute()
        if rc:
            salida[str(barra)] = {'error': f'ComShc terminó con el código {rc}'}
            continue
        aportes = {_id(m): _num(m, 'm:Ikss:bus1') for m in maquinas}
        salida[str(barra)] = {'ikss_ka': _num(objeto, 'm:Ikss'),
                              'maquinas_ka': {k: v for k, v in aportes.items() if v}}
    orden.iopt_allbus = OPCIONES_SHC['iopt_allbus']
    return salida


def cortocircuito(app, plan: dict) -> tuple[dict[str, Any], int]:
    """107:RF-61, T73: la red del área (``exportar_red``) y la Ik″ y S″k de cada barra con ``ComShc``, con los mismos
    ids, para compararlas con el motor abierto. Solo en una copia de trabajo: la orden se crea en su caso activo."""
    informe: dict[str, Any] = {'motor': 'digsilent', 'proyecto': plan.get('project')}
    prj = app.GetActiveProject()
    desc = getattr(prj, 'desc', None) if prj is not None else None
    lineas = desc if isinstance(desc, (list, tuple)) else [desc] if desc else []
    if not any(isinstance(x, str) and x.startswith(MARCA_COPIA) for x in lineas):
        informe['error'] = 'el proyecto activo no es una copia de trabajo del conversor: no se crea ninguna orden'
        return informe, 2
    informe['elementos'] = exportar_red(app, plan)
    orden = app.GetActiveStudyCase().CreateObject('ComShc', NOMBRE_SHC)
    if orden is None:
        informe['error'] = 'no se pudo crear la orden ComShc en el caso activo'
        return informe, 2
    try:
        for atributo, valor in OPCIONES_SHC.items():
            if orden.HasAttribute(atributo):
                setattr(orden, atributo, valor)
        informe['opciones_shc'] = {a: getattr(orden, a, None) for a in OPCIONES_SHC}
        rc = informe['codigo_orden'] = orden.Execute()
        if rc:
            informe['error'] = f'ComShc terminó con el código {rc}'
            return informe, 2
        barras = _objetos(app, '*.ElmTerm')
        informe['cortocircuito'] = {'ikss_ka': {_id(b): _num(b, 'm:Ikss') for b in barras},
                                    'skss_mva': {_id(b): _num(b, 'm:Skss') for b in barras}}
        if plan.get('contribuciones_en'):
            informe['contribuciones'] = _contribuciones(app, orden, barras, plan['contribuciones_en'])
    finally:
        orden.Delete()
    try:
        from convertersmartgrid.adaptadores.pit import red_pandapower as rp

        informe['comparacion'] = rp.comparar_con_digsilent(informe, str(plan['area']), str(plan['titular']))
    except Exception as exc:  # noqa: BLE001 - la Ik″ de DIgSILENT ya está en el informe; el motivo queda con ella
        informe['comparacion'] = {'error': f'{type(exc).__name__}: {exc}'}
    return informe, 0


def obras_y_casos(app, plan: dict, *, cancelado=lambda: False) -> tuple[dict[str, Any], int]:
    """107:RF-166 a RF-171: construir las obras, dejar cada año en «PIT/Año NN» con su demanda y exportar el ``.pfd``.
    Un paso que falla no oculta lo hecho: el informe lo lleva todo y el código es 2."""
    informe: dict[str, Any] = {'motor': 'digsilent', 'proyecto': plan.get('project')}
    # 084:RF-27: las bajas de las obras, los casos y escenarios renovados y las variaciones quitadas borran en el proyecto
    # activo; solo en una copia de trabajo (MARCA_COPIA) o en un .pfd que importó el conversor (su marca). Los modelos
    # del PIT de la carpeta del usuario (09-12: «son del usuario, nunca se borran») no llevan ninguna de las dos.
    prj = app.GetActiveProject()
    desc = getattr(prj, 'desc', None) if prj is not None else None
    lineas = desc if isinstance(desc, (list, tuple)) else [desc] if desc else []
    if not any(isinstance(x, str) and x.startswith((MARCA_COPIA, _modulo_pfd().MARCA)) for x in lineas):
        informe['error'] = ('el proyecto activo no es una copia de trabajo ni un .pfd importado por el conversor: '
                            'no se construye ni se borra nada')
        return informe, 2
    if plan.get('quitar_variaciones'):
        informe['quitadas'] = quitar_variaciones(app, plan)                                       # 107:RF-187
        if informe['quitadas'].get('error'):
            informe['error'] = informe['quitadas']['error']
            return informe, 2
    informe.update(construir_obras(app, plan, cancelado=cancelado))
    codigo = 0
    if plan.get('estructura'):
        informe['estructura'], codigo = reproducir_estructura(app, plan, cancelado=cancelado)      # 107:RF-181
        fallidos = [f'{c["carpeta"]}\\{c["caso"]}: {c["error"]}' for c in informe['estructura'].get('casos') or ()
                    if c.get('error')]
        if fallidos and codigo == 0:
            informe['estructura']['error'], codigo = '; '.join(fallidos), 2
    if plan.get('por_anios') and codigo == 0:
        casos, codigo = casos_por_anios(app, plan, cancelado=cancelado)
        informe['casos_por_anios'] = casos
    if plan.get('exportar_pfd') and codigo == 0:
        informe['pfd'] = exportar_pfd(app, plan)
        if informe['pfd'].get('error'):
            codigo = 2
    errores = [f.get('obra') for f in informe['obras'] if f.get('estado') == 'otra_fecha']
    if errores:
        informe['avisos'] = [f'{o}: su variación ya estaba con otra fecha; no se cambia' for o in errores]
    if codigo:
        informe['error'] = ((informe.get('estructura') or {}).get('error')
                            or (informe.get('casos_por_anios') or {}).get('error')
                            or (informe.get('pfd') or {}).get('error'))
    return informe, codigo


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Red de transmisión del área y sus estudios por año en DIgSILENT (spec 107)')
    p.add_argument('--plan', required=True, help='JSON con project, folder, area, titular, anios y estudios')
    p.add_argument('--output-json', required=True, help='Informe que lee el PIT')
    p.add_argument('--exportar-red', action='store_true', help='Solo exportar la red al contrato RedArea')
    p.add_argument('--cancel-file', help='Si aparece, no se empieza otro año (086:RF-184)')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, cancelado_por, conectar

    try:
        app = conectar('pit_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    copia = None
    try:
        from cargas_pf import activar_proyecto

        if plan.get('listar_carpeta'):                                                       # 107:RF-174
            informe, codigo = listar_carpeta(app, plan)
        elif plan.get('copiar_de'):
            # 107:RF-165, RF-174: se trabaja sobre una copia del modelo, nunca sobre él.
            copia = copiar_proyecto(app, plan)
            plan = {**plan, 'project': copia['copia']}
        if plan.get('listar_carpeta'):
            pass
        elif activar_proyecto(app, plan['project'], plan.get('folder')) is None:
            informe, codigo = {'error': f'No se encontró el proyecto {plan["project"]!r}.'}, 2
        elif plan.get('leer_modelo'):
            # 107:RF-165, RF-177: la estructura y las obras del modelo (de su copia), con el diagnóstico de solo
            # lectura de tools/pfd_diagnostico.py; el PIT la analiza con estructura_pfd y obras_pfd.
            informe, codigo = {'diagnostico': {'esquema': 'csg-pfd-diagnostico-v1', 'proyectos': [
                _modulo_pfd().diagnosticar(app, app.GetActiveProject())]}}, 0
        elif plan.get('obras_pfd') is not None:
            informe, codigo = obras_y_casos(app, plan, cancelado=cancelado_por(args.cancel_file))  # 107:RF-166
        elif plan.get('cortocircuito'):
            informe, codigo = cortocircuito(app, plan)                                        # 107:RF-61, T73
        elif args.exportar_red or plan.get('exportar_red'):
            # 107:RF-19: desde la web, la red del área del proyecto (en su copia) para el libro de la red del espacio.
            caso = _activar_caso(app, plan['caso_origen']) if plan.get('caso_origen') else None
            informe, codigo = {'elementos': exportar_red(app, plan), 'caso': caso}, 0
        elif plan.get('por_anios'):
            informe, codigo = casos_por_anios(app, plan, cancelado=cancelado_por(args.cancel_file))   # 107 T64
        else:
            informe, codigo = estudiar(app, plan, cancelado=cancelado_por(args.cancel_file))
    except Exception as exc:  # noqa: BLE001 - el informe dice el error en vez de perderse
        traceback.print_exc()
        informe, codigo = {'error': f'Error inesperado: {exc}'}, 1
    if plan.get('borrar_copia') and not plan.get('listar_carpeta'):
        # 107:RF-165: la copia de una lectura no se queda en la carpeta del PIT, tampoco tras un error (T73, 09-12: la
        # exportación cayó y la copia del área quedó en la carpeta). Sin copiar_de, la del plan, si es una copia.
        try:
            informe['copia'] = {**(copia or {'copia': plan.get('project')}),
                                **borrar_copia(app, plan, (copia or {}).get('copia') or str(plan.get('project')))}
        except Exception as exc:  # noqa: BLE001 - lo hecho no se pierde por no poder borrar la copia
            traceback.print_exc()
            informe['copia'] = {**(copia or {}), 'borrada': False, 'motivo': f'{type(exc).__name__}: {exc}'}
    elif copia is not None:
        informe['copia'] = copia
    Path(args.output_json).write_text(json.dumps(informe, indent=2, ensure_ascii=False, default=str) + '\n',
                                      encoding='utf-8')
    print(f'Informe: {args.output_json}')
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

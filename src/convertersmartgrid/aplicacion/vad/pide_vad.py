"""Incorporación del PIDE aprobado al VAD: el contrato 072 → 108 (108:RF-17).

El TdR (numeral 7.5 y cargos adicionales, 3) incorpora al VAD de las empresas bajo el ámbito del FONAFE la inversión,
el COyM y la demanda adicionales del PIDE **aprobado por Osinergmin**. El PIDE lo produce la spec 072; aquí solo se
lee lo que ella entrega, con este contrato (versión ``pide_vad_v1``)::

    {
      "contrato": "pide_vad_v1",
      "id": "...",                    # identificador del PIDE en la 072
      "estado": "aprobado",           # solo «aprobado» se incorpora
      "acto_aprobacion": "...",       # resolución que lo aprueba
      "periodo": "AAAA-AAAA",         # periodo tarifario del VAD al que se incorpora
      "moneda": "...",
      "huella": "<sha256 del PIDE en la 072>",
      "niveles": {"<nivel>": {"inversion": [año 1, …], "oym": [...], "demanda": [...]}}
    }

La anualidad de la inversión adicional se calcula con el FRC de la única fórmula del conversor (``util.frc``), la tasa
``vad.tasa_actualizacion`` y la vida útil ``vad.vida_util_anios``; el VAD ajustado, con la fórmula registrada
(``vad.formula.pide_ajustado``) y la misma tasa; el número de años es ``vad.pide.anios``. Nada de eso está en el código
(108:RF-13).

Una sola tasa (UNA-TASA). La tasa del art. 79 de la LCE está UNA vez en el registro, en la regla principal
``pit.tasa_actualizacion`` (DL 25844); ``vad.tasa_actualizacion`` es una remisión,
``{"mismas_que": "pit.tasa_actualizacion"}``, con la cita del TdR, y :func:`regla_remitida` la sigue. El factor que
publica el TdR (``vad.frc``, 0,124144 para el 12 % y 30 años) es un contraste: si el FRC calculado no cuadra con él a 6
decimales, se usa el calculado y se avisa. Así un cambio de la tasa en la LCE mueve a la vez el VAD y el PIT.

Sin PIDE aprobado, con el ámbito sin declarar, de otro periodo o en otra moneda, **no se incorpora nada** y se dice
por qué: el VAD base queda como estaba.

Obras con su año de entrada (contrato ``pide_vad_v2``, 108:RF-29 a RF-34). Usuario, 2026-12-05: «todo el
planeamiento vinculado año a año». El ``v1`` trae la inversión de cada nivel por año de gasto, en bloque: el VAD no
sabe qué obra es ni desde cuándo está en servicio. El ``v2`` trae las obras que da el motor por año de la spec 030
(:class:`~convertersmartgrid.dominio.obra_por_anio.ObraPorAnio`), cada una con su año de entrada, y en vez de
``inversion`` por nivel::

    {"contrato": "pide_vad_v2", ..., "anio_base": AAAA,          # el año calendario del año 0
     "niveles": {"<nivel>": {"oym": [...], "demanda": [...]}},
     "obras": [{"obra": "...", "anio_entrada": k, "costo": x, "nivel": "<nivel>", "alimentador": "...",
                "sistema": "..."}]}

La anualidad del VNR adicional del año n (aΔVNR(n) de la fórmula del numeral 7.5) es la de las obras en servicio ese
año: cada obra suma su costo × FRC desde su año de entrada y durante su vida útil, nunca antes
(:func:`anualidad_por_anio`). La tasa y la vida útil son las del registro, las mismas del ``v1``. Lo que el VAD ya
reconoce no se suma otra vez: las obras que el estudio declara reconocidas en la empresa modelo para la demanda actual,
y las que entran hasta el año del corte del VNR, que ya están en el aVNR (vínculo «vad consume de pide» de
``config/modulos/vinculos.json``: «evitar duplicación de inversiones»). Las que entran después del corte no están en el
VNR, que no cambia: el informe las nombra (:func:`lineas_fuera_del_vnr`).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

# La remisión «mismas_que» la resuelve el registro, en un solo sitio (UNA-TASA v2); se reexporta para quien la
# importaba de aquí.
from ...dominio.registro_normativo import (  # noqa: F401
    RegistroError,
    RegistroNormativo,
    ReglaRemitida,
    ReglaVigente,
    remite_a,
    regla_remitida,
)
from ...dominio.obra_por_anio import ObraPorAnio, obras_desde_filas
from ...dominio.util import frc as factor_recuperacion
from . import VadError
from .formulas import FormulaError, evaluar

CONTRATO = 'pide_vad_v1'
#: 108:RF-29: el PIDE con sus obras y el año de entrada de cada una.
CONTRATO_V2 = 'pide_vad_v2'
_PERIODO = re.compile(r'\d{4}-\d{4}')
_SHA = re.compile(r'[0-9a-f]{64}')
_CORTE = re.compile(r'(\d{4})-12-31')
#: Las reglas de las que sale la anualidad de cada obra (108:RF-31): la tasa (remisión al art. 79 de la LCE) y la vida.
REGLAS_ANUALIDAD = ('vad.tasa_actualizacion', 'vad.vida_util_anios')


@dataclass(frozen=True)
class NivelPide:
    inversion: tuple[float, ...]
    oym: tuple[float, ...]
    demanda: tuple[float, ...]


@dataclass(frozen=True)
class PideAprobado:
    id: str
    estado: str
    acto_aprobacion: str
    periodo: str
    moneda: str
    huella: str
    niveles: Mapping[str, NivelPide] = field(default_factory=dict)
    contrato: str = CONTRATO
    #: v2: el año calendario del año 0 del plan, y las obras con su año de entrada (108:RF-29).
    anio_base: int | None = None
    obras: tuple[ObraPorAnio, ...] = ()


def _serie(valor: Any, donde: str) -> tuple[float, ...]:
    if not isinstance(valor, (list, tuple)) or not valor:
        raise VadError(f'{donde} tiene que ser una lista de valores por año, no {valor!r}')
    out = []
    for i, x in enumerate(valor, 1):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
            raise VadError(f'{donde}, año {i}: tiene que ser un número no negativo, no {x!r}')
        out.append(float(x))
    return tuple(out)


def pide_desde_dict(datos: Mapping[str, Any]) -> PideAprobado:
    """Lee y valida lo que entrega la 072; un campo que falta o un tipo inesperado se nombran."""
    if not isinstance(datos, Mapping):
        raise VadError(f'el PIDE entregado no es un objeto: {type(datos).__name__}')
    contrato = datos.get('contrato')
    if contrato not in (CONTRATO, CONTRATO_V2):
        raise VadError(f'el PIDE entregado no sigue el contrato {CONTRATO} ni el {CONTRATO_V2} (trae {contrato!r})')
    for campo in ('id', 'estado', 'acto_aprobacion', 'periodo', 'moneda', 'huella'):
        if not isinstance(datos.get(campo), str) or not datos[campo].strip():
            raise VadError(f'el PIDE entregado no trae «{campo}»')
    if not _PERIODO.fullmatch(datos['periodo']):
        raise VadError(f'el periodo del PIDE tiene que ser «AAAA-AAAA», no {datos["periodo"]!r}')
    if not _SHA.fullmatch(datos['huella']):
        raise VadError('la huella del PIDE tiene que ser un sha256 en hexadecimal')
    niveles = datos.get('niveles')
    if not isinstance(niveles, Mapping) or not niveles:
        raise VadError('el PIDE entregado no trae ningún nivel de tensión')
    if contrato == CONTRATO_V2:
        return _pide_v2(datos, niveles)
    leidos: dict[str, NivelPide] = {}
    for nivel, series in niveles.items():
        if not isinstance(series, Mapping):
            raise VadError(f'el nivel {nivel} del PIDE no es un objeto')
        nivel_pide = NivelPide(*(_serie(series.get(c), f'{c} del nivel {nivel}') for c in ('inversion', 'oym',
                                                                                           'demanda')))
        if len({len(nivel_pide.inversion), len(nivel_pide.oym), len(nivel_pide.demanda)}) != 1:
            raise VadError(f'las series del nivel {nivel} del PIDE tienen distinto número de años')
        leidos[str(nivel)] = nivel_pide
    return PideAprobado(datos['id'], datos['estado'], datos['acto_aprobacion'], datos['periodo'], datos['moneda'],
                        datos['huella'], leidos)


def _pide_v2(datos: Mapping[str, Any], niveles: Mapping[str, Any]) -> PideAprobado:
    """108:RF-29: el PIDE con sus obras por año; la inversión de cada nivel sale de ellas, no de una serie aparte."""
    anio_base = datos.get('anio_base')
    if isinstance(anio_base, bool) or not isinstance(anio_base, int):
        raise VadError(f'el PIDE {CONTRATO_V2} no trae «anio_base» (el año calendario del año 0): {anio_base!r}')
    filas = datos.get('obras')
    if not isinstance(filas, list):
        raise VadError(f'el PIDE {CONTRATO_V2} no trae «obras» (la lista de obras con su año de entrada)')
    try:
        obras = tuple(obras_desde_filas(filas))
    except ValueError as exc:
        raise VadError(f'obras del PIDE: {exc}') from exc
    series: dict[str, tuple[tuple[float, ...], tuple[float, ...]]] = {}
    for nivel, s in niveles.items():
        if not isinstance(s, Mapping):
            raise VadError(f'el nivel {nivel} del PIDE no es un objeto')
        oym, demanda = (_serie(s.get(c), f'{c} del nivel {nivel}') for c in ('oym', 'demanda'))
        if len(oym) != len(demanda):
            raise VadError(f'las series del nivel {nivel} del PIDE tienen distinto número de años')
        series[str(nivel)] = (oym, demanda)
    ajenas = sorted({o.obra for o in obras if o.nivel not in series})
    if ajenas:
        raise VadError(f'obras del PIDE sin un nivel de tensión del PIDE: {", ".join(ajenas)}')
    leidos = {}
    for nivel, (oym, demanda) in series.items():
        # La inversión del nivel por año de entrada (0 … n), solo para enseñarla: la anualidad sale de las obras.
        inversion = [0.0] * (len(oym) + 1)
        for o in obras:
            if o.nivel == nivel and o.costo is not None and o.anio_entrada < len(inversion):
                inversion[o.anio_entrada] += float(o.costo)
        leidos[nivel] = NivelPide(tuple(inversion), oym, demanda)
    return PideAprobado(datos['id'], datos['estado'], datos['acto_aprobacion'], datos['periodo'], datos['moneda'],
                        datos['huella'], leidos, CONTRATO_V2, anio_base, obras)


#: 108:RF-44 (T43): lo que cada fila del motor por año de la 030 tiene que traer para entrar al VAD. Hoy sus filas traen
#: nombre, año, alimentador y variación: sin costo no hay anualidad, y sin nivel no se sabe a qué VAD suma.
CAMPOS_PARA_EL_VAD = ('costo', 'nivel')


def pide_v2_desde_motor(filas: Iterable[Mapping[str, Any]], *, cabecera: Mapping[str, Any]) -> PideAprobado:
    """108:RF-44: el PIDE ``pide_vad_v2`` desde las filas del motor por año (una por variación de la misma obra) y la
    cabecera del PIDE (id, estado, acto, periodo, moneda, huella, ``anio_base`` y niveles con su OyM y demanda). Si
    alguna fila no trae su costo o su nivel, se rechazan todas nombrando cada obra y el campo: nada se inventa."""
    filas = list(filas)
    faltan = []
    for i, fila in enumerate(filas, 1):
        if not isinstance(fila, Mapping):
            raise VadError(f'la fila {i} del motor por año no es un objeto')
        sin = [c for c in CAMPOS_PARA_EL_VAD if fila.get(c) in (None, '')]
        if sin:
            nombre = fila.get('obra') or fila.get('nombre') or f'fila {i}'
            faltan.append(f'{nombre}: sin ' + ' ni '.join(f'«{c}»' for c in sin))
    if faltan:
        raise VadError('las obras del motor por año no traen lo que el VAD necesita (el costo y el nivel de tensión '
                       'de cada obra): ' + '; '.join(faltan))
    return pide_desde_dict({**dict(cabecera), 'contrato': CONTRATO_V2, 'obras': filas})


def filas_del_plan_por_anios(plan: Mapping[str, Any], alternativas_de: Mapping[str, Iterable[Mapping[str, Any]]], *,
                             nivel_de: str | Mapping[str, str], sistema: str = '') -> list[dict[str, Any]]:
    """108:RF-29, RF-30 (108 T38): las filas del motor por año de la 030 (``pide_corto_plazo.plan_por_anios``) con lo que
    el VAD necesita (RF-44). El costo de cada obra es la ``inversion`` de su alternativa en la escalera del alimentador
    (``alternativas_de``, las mismas que recibió el motor), nunca uno supuesto: la que no lo trae queda sin costo y
    :func:`pide_v2_desde_motor` la rechaza nombrándola. ``nivel_de`` es el nivel de tensión del VAD de las obras de cada
    alimentador (o uno para todos), como lo declare el estudio. Entran las obras con variación y las que entraron sin
    ella (``sin_variacion``: la obra existe igual); las de después del periodo son del largo plazo y no entran."""
    filas = []
    for o in [*(plan.get('obras') or ()), *(plan.get('sin_variacion') or ())]:
        alimentador = str(o['alimentador'])
        alt = next((a for a in alternativas_de.get(alimentador) or () if a.get('nombre') == o.get('nombre')), {})
        nivel = nivel_de if isinstance(nivel_de, str) else (nivel_de or {}).get(alimentador)
        filas.append({'obra': str(o['nombre']), 'anio': int(o['anio']), 'alimentador': alimentador,
                      'sistema': sistema, 'variacion': o.get('variacion'), 'costo': alt.get('inversion'),
                      'nivel': nivel})
    return filas


#: 108:RF-148: lo que deja cada corrida del motor por año de la 030 para el VAD, en la carpeta de planes del espacio
#: (``planes/pide_motor_por_anio_<proyecto>.json``): sus filas con costo y sistema, el año 0 y cuándo se hizo.
MOTOR_POR_ANIO = 'pide_motor_por_anio_'
#: 108:RF-148: lo que la cabecera del PIDE tiene que declarar para tomar las obras de la última corrida: el VAD base por
#: nivel, la OyM y la demanda de cada nivel, la moneda y el nivel de tensión de las obras de cada alimentador.
CABECERA_DEL_MOTOR = ('base', 'niveles', 'moneda', 'nivel_de')


def contenido_motor_por_anio(proyecto: str, plan: Mapping[str, Any],
                             alternativas_de: Mapping[str, Iterable[Mapping[str, Any]]], *,
                             sistema_de: Mapping[str, str], anio_base: int | None, fecha: str) -> dict[str, Any]:
    """108:RF-148: lo que guarda una corrida del corto plazo por años para el VAD: las filas de
    :func:`filas_del_plan_por_anios` sin nivel (lo declara el estudio del VAD) y con el sistema de cada alimentador."""
    filas = filas_del_plan_por_anios(plan, alternativas_de, nivel_de={})
    for f in filas:
        f['sistema'] = str(sistema_de.get(f['alimentador']) or '')
    return {'proyecto': proyecto, 'fecha': fecha, 'anio_base': anio_base, 'filas': filas}


def ultima_corrida_del_motor(planes: Path | str) -> Path | None:
    """108:RF-148: la corrida del motor por año más reciente de la carpeta de planes (por su fecha), o ``None``."""
    carpeta = Path(planes)
    corridas = []
    for ruta in carpeta.glob(f'{MOTOR_POR_ANIO}*.json') if carpeta.is_dir() else ():
        try:
            corridas.append((str(json.loads(ruta.read_text(encoding='utf-8')).get('fecha') or ''), ruta.name, ruta))
        except (OSError, ValueError, AttributeError):
            continue
    return max(corridas)[2] if corridas else None


def pide_desde_la_ultima_corrida(planes: Path | str, cabecera: Mapping[str, Any] | None, *,
                                 periodo: str) -> tuple[dict[str, Any] | None, PideAprobado | None, str]:
    """108:RF-148: sin el PIDE en el caso, el ``pide_vad_v2`` desde la última corrida del motor por año del espacio y
    la cabecera que declara el estudio (``estudio.pide_cabecera``). Devuelve la cabecera completada, el PIDE y un
    motivo vacío; si no se puede, ``(None, None, motivo)``: lo que falta se nombra y nada se inventa.

    La aprobación no se deduce: sin ``estado`` y ``acto_aprobacion`` en la cabecera el PIDE entra como propuesto y la
    incorporación dice que no está aprobado. La huella es la del fichero de la corrida y el año 0, el de la corrida."""
    ruta = ultima_corrida_del_motor(planes)
    if ruta is None:
        return None, None, ('el caso no trae el PIDE aprobado («estudio.pide») y el espacio no tiene ninguna corrida '
                            'del PIDE por años de donde tomar sus obras')
    cabecera = dict(cabecera or {})
    faltan = [c for c in CABECERA_DEL_MOTOR if cabecera.get(c) in (None, '', {}, [])]
    if faltan:
        return None, None, (f'la última corrida del PIDE ({ruta.name}) trae sus obras, y el caso no declara en '
                            '«estudio.pide_cabecera» ' + ', '.join(f'«{c}»' for c in faltan))
    corrida = json.loads(ruta.read_text(encoding='utf-8'))
    nivel_de = cabecera['nivel_de']
    filas = []
    for f in corrida.get('filas') or []:
        nivel = nivel_de if isinstance(nivel_de, str) else (nivel_de or {}).get(str(f.get('alimentador')))
        filas.append({**f, 'nivel': f.get('nivel') or nivel})
    anio_base = cabecera.get('anio_base', corrida.get('anio_base'))
    cab_pide = {'id': str(cabecera.get('id') or f"motor-{corrida.get('proyecto') or ''}"),
                'estado': str(cabecera.get('estado') or 'propuesto'),
                'acto_aprobacion': str(cabecera.get('acto_aprobacion') or 'sin acto de aprobación'),
                'periodo': str(cabecera.get('periodo') or periodo), 'moneda': str(cabecera['moneda']),
                'huella': hashlib.sha256(ruta.read_bytes()).hexdigest(), 'anio_base': anio_base,
                'niveles': cabecera['niveles']}
    pide = pide_v2_desde_motor(filas, cabecera=cab_pide)
    return {**cabecera, 'pide': {**cab_pide, 'contrato': CONTRATO_V2, 'obras': filas}, 'corrida': ruta.name}, pide, ''


def anio_de_corte(valor: Any) -> int:
    """108:RF-33: el año del VNR, que se valora al 31 de diciembre (art. 17.2 de la Guía, 108:RF-23): «AAAA-12-31» o el
    año. Otra fecha se rechaza: el VNR no tiene cortes a mitad de año, y suponer uno movería obras de un lado al otro."""
    if isinstance(valor, int) and not isinstance(valor, bool):
        return valor
    m = _CORTE.fullmatch(str(valor or '').strip())
    if not m:
        raise VadError(f'el corte del VNR va como «AAAA-12-31» o como el año, no {valor!r}')
    return int(m.group(1))


@dataclass(frozen=True)
class ObraEnElVad:
    """Qué hizo el VAD con una obra del PIDE y por qué (108:RF-30, RF-32)."""

    obra: ObraPorAnio
    #: ``suma``, ``reconocida_en_vad``, ``en_el_vnr``, ``sin_costo`` o ``fuera_del_horizonte``.
    estado: str
    #: La anualidad que suma cada año en servicio (solo si ``suma``).
    anualidad: float | None = None
    motivo: str = ''


@dataclass(frozen=True)
class AnualidadPorAnio:
    """La anualidad del VNR adicional año a año (aΔVNR(n), n = 0 … años) y lo que entra en la TIR (108:RF-30, RF-34)."""

    anio_base: int | None
    anualidad: tuple[float, ...]
    #: La inversión de cada año: el costo de las obras que entran ese año (el flujo de inversión de la TIR).
    inversion: tuple[float, ...]
    #: El VNR real más las obras en servicio cada año; ``None`` sin VNR real.
    vnr: tuple[float, ...] | None
    obras: tuple[ObraEnElVad, ...]
    #: Las obras que entran después del corte del VNR, que por eso no están en él (108:RF-33).
    fuera_del_vnr: tuple[ObraPorAnio, ...]
    anio_corte_vnr: int | None
    tasa: float
    vida_util_anios: float
    frc: float
    reglas: Mapping[str, str] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()


def anualidad_por_anio(registro: RegistroNormativo, obras: Iterable[ObraPorAnio], *, anios: int,
                       anio_base: int | None = None, reconocidas: Iterable[str] = (),
                       anio_corte_vnr: int | None = None, vnr_real: float | None = None,
                       fecha: str | None = None) -> AnualidadPorAnio:
    """108:RF-30 a RF-34: cada obra suma su costo × FRC desde su año de entrada y durante su vida útil, con la tasa y la
    vida útil del registro (nunca constantes); lo que el VAD ya reconoce no se suma; lo que entra después del corte del
    VNR se nombra. ``reconocidas``: los nombres de las obras que el estudio declara reconocidas en la empresa modelo."""
    if isinstance(anios, bool) or not isinstance(anios, int) or anios < 0:
        raise VadError(f'el número de años de la anualidad tiene que ser un entero desde 0, no {anios!r}')
    if anio_corte_vnr is not None and anio_base is None:
        raise VadError('sin el año calendario del año 0 no se sabe qué obras entran después del corte del VNR')
    reglas: dict[str, ReglaRemitida] = {}
    for c in REGLAS_ANUALIDAD:
        try:
            reglas[c] = regla_remitida(registro, c, fecha)
        except RegistroError as exc:
            raise VadError(f'el registro no trae {c} ({exc}): sin ella no hay anualidad de las obras') from exc
        if not reglas[c].obligatoria:
            raise VadError(f'la regla {c} no obliga (norma no comprobada o sin cita): no hay anualidad de las obras')
    tasa, vida = (_numero(reglas[c].valor) for c in REGLAS_ANUALIDAD)
    if tasa is None or vida is None or vida <= 0:
        raise VadError('la tasa o la vida útil registradas no son números válidos: no hay anualidad de las obras')
    factor = factor_recuperacion(tasa, vida)
    reconocidas = {str(r) for r in reconocidas}
    anualidad, inversion, en_servicio = [0.0] * (anios + 1), [0.0] * (anios + 1), [0.0] * (anios + 1)
    filas: list[ObraEnElVad] = []
    fuera: list[ObraPorAnio] = []
    vistas: set[tuple[str, str, str]] = set()
    for o in obras:
        if o.clave in vistas:
            raise VadError(f'la obra {o.obra} viene dos veces: su inversión se contaría dos veces')
        vistas.add(o.clave)
        if o.obra in reconocidas:
            filas.append(ObraEnElVad(o, 'reconocida_en_vad', motivo='la reconoce el VAD de la empresa modelo para la '
                                     'demanda actual: no se suma otra vez'))
            continue
        if anio_corte_vnr is not None:
            calendario = int(anio_base) + o.anio_entrada
            if calendario <= anio_corte_vnr:
                filas.append(ObraEnElVad(o, 'en_el_vnr', motivo=f'entra en {calendario}, dentro del VNR al 31-12-'
                                         f'{anio_corte_vnr}: ya está en el aVNR'))
                continue
            fuera.append(o)
        if o.costo is None:
            filas.append(ObraEnElVad(o, 'sin_costo', motivo='sin costo: hueco nombrado, no suma'))
            continue
        if o.anio_entrada > anios:
            filas.append(ObraEnElVad(o, 'fuera_del_horizonte', motivo=f'entra el año {o.anio_entrada}, después de los '
                                     f'{anios} años de la anualidad'))
            continue
        a = float(o.costo) * factor
        for n in range(o.anio_entrada, anios + 1):
            if n < o.anio_entrada + vida:
                anualidad[n] += a
                en_servicio[n] += float(o.costo)
        inversion[o.anio_entrada] += float(o.costo)
        filas.append(ObraEnElVad(o, 'suma', a))
    avisos = [f'la obra {f.obra.obra} no tiene costo: queda fuera de la anualidad como hueco nombrado'
              for f in filas if f.estado == 'sin_costo']
    if anio_corte_vnr is None:
        avisos.append('sin el corte del VNR no se sabe qué obras del PIDE están ya en él')
    huellas = {c: rv.huella() for c, rv in reglas.items()}
    huellas.update({rv.principal.regla.clave: rv.principal.huella() for rv in reglas.values()
                    if rv.principal is not rv.remision})
    vnr = None if vnr_real is None else tuple(float(vnr_real) + x for x in en_servicio)
    return AnualidadPorAnio(anio_base, tuple(anualidad), tuple(inversion), vnr, tuple(filas), tuple(fuera),
                            anio_corte_vnr, float(tasa), float(vida), factor, huellas, tuple(avisos))


def lineas_fuera_del_vnr(fuera: Iterable[ObraPorAnio], *, anio_base: int | None,
                         anio_corte_vnr: int | None) -> list[str]:
    """108:RF-33: el texto del informe con las obras del PIDE que no están en el VNR porque entran después de su corte."""
    if anio_corte_vnr is None:
        return ['Sin el corte del VNR en el estudio: no se puede decir qué obras del PIDE están ya en él.']
    fuera = sorted(fuera, key=lambda o: (o.anio_entrada, o.sistema, o.alimentador, o.obra))
    if not fuera:
        return [f'Todas las obras del PIDE entran hasta el VNR al 31-12-{anio_corte_vnr}.']
    lineas = [f'Obras del PIDE que no están en el VNR al 31-12-{anio_corte_vnr}, porque entran después:']
    for o in fuera:
        donde = ' / '.join(x for x in (o.sistema, o.alimentador) if x)
        lineas.append(f'{o.obra} ({donde}): entra el año {o.anio_entrada}'
                      + ('' if anio_base is None else f' ({int(anio_base) + o.anio_entrada})'))
    return lineas


@dataclass(frozen=True)
class VadNivel:
    """El VAD base de un nivel de tensión: anualidad, COyM y demanda del año 0."""

    anualidad: float
    oym: float
    demanda: float


@dataclass(frozen=True)
class Incorporacion:
    #: True solo si el PIDE se incorporó en todos los niveles pedidos.
    incorporado: bool
    #: Nivel → VAD ajustado (solo si se incorporó).
    vad_ajustado: Mapping[str, float] = field(default_factory=dict)
    #: Por qué no se incorporó, o lo que hay que saber de lo incorporado.
    avisos: tuple[str, ...] = ()
    #: Reglas usadas → huella; y el PIDE de la 072 que se usó (id, acto y huella).
    reglas: Mapping[str, str] = field(default_factory=dict)
    pide: Mapping[str, str] = field(default_factory=dict)
    #: v2 (108:RF-30 a RF-34): la anualidad año a año de cada nivel, y la de todas las obras (con el VNR, para la TIR).
    por_anio: Mapping[str, AnualidadPorAnio] = field(default_factory=dict)
    total: AnualidadPorAnio | None = None


def _numero(valor: Any) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return None
    return float(valor)


def _no(aviso: str) -> Incorporacion:
    return Incorporacion(False, avisos=(aviso,))


def incorporar_pide(registro: RegistroNormativo, base: Mapping[str, VadNivel], pide: PideAprobado | None, *,
                    ambito_fonafe: bool | None, periodo: str, moneda: str,
                    fecha: str | None = None, reconocidas: Iterable[str] = (), anio_corte_vnr: int | None = None,
                    vnr_real: float | None = None) -> Incorporacion:
    """El VAD ajustado por nivel con el PIDE aprobado, o ninguno con el motivo (108:RF-17). Con el contrato v2, aΔVNR(n)
    es la anualidad de las obras en servicio el año n (108:RF-30), sin lo que el VAD ya reconoce (``reconocidas`` y lo
    que entra hasta ``anio_corte_vnr``, 108:RF-32); ``vnr_real`` da el VNR año a año para la TIR (108:RF-34)."""
    if ambito_fonafe is None:
        return _no('el estudio no declara si la empresa está en el ámbito del FONAFE: no se incorpora el PIDE')
    if not ambito_fonafe:
        return Incorporacion(False)
    if pide is None:
        return _no('la empresa está en el ámbito del FONAFE y no hay PIDE aprobado entregado por la 072: no se '
                   'incorpora nada')
    if pide.estado != 'aprobado':
        return _no(f'el PIDE {pide.id} está «{pide.estado}», no aprobado: no se incorpora nada')
    if pide.periodo != periodo:
        return _no(f'el PIDE {pide.id} es del periodo {pide.periodo} y el estudio del {periodo}: no se incorpora')
    if pide.moneda != moneda:
        return _no(f'el PIDE {pide.id} está en {pide.moneda} y el VAD en {moneda}: no se suman monedas distintas')
    if not base:
        raise VadError('no hay ningún nivel de tensión en el VAD base')
    sin_pide = sorted(set(base) - set(pide.niveles))
    sobran = sorted(set(pide.niveles) - set(base))
    if sobran:
        return _no(f'el PIDE {pide.id} trae niveles que el VAD base no tiene: {", ".join(sobran)}')
    claves = ('vad.frc', 'vad.vida_util_anios', 'vad.tasa_actualizacion', 'vad.pide.anios',
              'vad.formula.pide_ajustado')
    reglas: dict[str, ReglaRemitida] = {}
    faltan = []
    for c in claves:
        try:
            reglas[c] = regla_remitida(registro, c, fecha)
        except RegistroError as exc:
            faltan.append(c if str(exc).startswith('ninguna norma') else f'{c} ({exc})')
    if faltan:
        return _no(f'el registro no trae {", ".join(faltan)}: no se incorpora el PIDE')
    no_obligan = [c for c, rv in reglas.items() if not rv.obligatoria]
    if no_obligan:
        return _no(f'las reglas {", ".join(no_obligan)} no obligan (norma no comprobada o sin cita): no se incorpora')
    tasa, vida = _numero(reglas['vad.tasa_actualizacion'].valor), _numero(reglas['vad.vida_util_anios'].valor)
    frc_tdr = _numero(reglas['vad.frc'].valor)
    if tasa is None or vida is None or vida <= 0 or frc_tdr is None:
        return _no('la tasa, la vida útil o el factor del TdR registrados no son números válidos: no se incorpora')
    frc = factor_recuperacion(tasa, vida)
    aviso_frc: tuple[str, ...] = ()
    if round(frc, 6) != round(frc_tdr, 6):
        aviso_frc = ((f'el FRC con la tasa vigente ({tasa:g}) y {vida:g} años es {frc:.6f} y el TdR publica '
                      f'{frc_tdr:.6f} (vad.frc): se usa el calculado'),)
    anios = reglas['vad.pide.anios'].valor
    formula = reglas['vad.formula.pide_ajustado'].valor
    por_anio: dict[str, AnualidadPorAnio] = {}
    total = None
    avisos_obras: list[str] = []
    if pide.contrato == CONTRATO_V2:
        try:
            for nivel in sorted(set(base) & set(pide.niveles)):
                por_anio[nivel] = anualidad_por_anio(
                    registro, [o for o in pide.obras if o.nivel == nivel], anios=int(anios), anio_base=pide.anio_base,
                    reconocidas=reconocidas, anio_corte_vnr=anio_corte_vnr, fecha=fecha)
            total = anualidad_por_anio(registro, pide.obras, anios=int(anios), anio_base=pide.anio_base,
                                       reconocidas=reconocidas, anio_corte_vnr=anio_corte_vnr, vnr_real=vnr_real,
                                       fecha=fecha)
        except VadError as exc:
            return _no(f'la anualidad de las obras del PIDE {pide.id} no se puede calcular: {exc}')
        avisos_obras = list(total.avisos)
    ajustado: dict[str, float] = {}
    for nivel, vb in base.items():
        if nivel not in pide.niveles:
            continue
        np_ = pide.niveles[nivel]
        if nivel in por_anio:
            if len(np_.oym) != anios:
                return _no(f'el PIDE {pide.id} trae {len(np_.oym)} años en {nivel} y el TdR registrado pide {anios}')
            # aΔVNR(n), n = 1 … años: lo de las obras en servicio ese año, desde su año de entrada (108:RF-30).
            advnr = list(por_anio[nivel].anualidad[1:anios + 1])
        else:
            if len(np_.inversion) != anios:
                return _no(f'el PIDE {pide.id} trae {len(np_.inversion)} años en {nivel} y el TdR registrado pide '
                           f'{anios}')
            advnr = [x * float(frc) for x in np_.inversion]
        valores = {'aVNR0': vb.anualidad, 'OyM0': vb.oym, 'POT0': vb.demanda, 'i': float(tasa),
                   'aDVNR': advnr, 'DOyM': list(np_.oym), 'DPOT': list(np_.demanda)}
        try:
            ajustado[nivel] = evaluar(formula, valores)
        except FormulaError as exc:
            return _no(f'el VAD ajustado de {nivel} no se puede calcular: {exc}')
    avisos = tuple(f'el nivel {n} no tiene inversión en el PIDE {pide.id}: queda su VAD base' for n in sin_pide)
    huellas = {c: rv.huella() for c, rv in reglas.items()}
    huellas.update({rv.principal.regla.clave: rv.principal.huella() for rv in reglas.values()
                    if rv.principal is not rv.remision})
    return Incorporacion(True, ajustado, avisos + aviso_frc + tuple(avisos_obras), huellas,
                         {'id': pide.id, 'acto_aprobacion': pide.acto_aprobacion, 'huella': pide.huella},
                         por_anio, total)

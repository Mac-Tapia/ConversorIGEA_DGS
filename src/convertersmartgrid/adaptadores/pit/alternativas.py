"""Alternativas de transmisión mutuamente excluyentes y su comparación (107:RF-5, 107:RF-8).

Cada alternativa es un conjunto de cambios sobre la red del área (altas con su costo, bajas), y todas se evalúan con
la **misma demanda y el mismo motor**, que el resultado fija con su huella. Se valora:

- la inversión con ``costos_fuentes.valorar_obra`` (ámbito ``transmision``), o con un módulo del libro CAPEX de la
  empresa (``set_nueva.leer_modulos_pit``), que es de la empresa y no oficial, y así se rotula;
- el COyM **por elemento**: su costo de inversión por el porcentaje de ``pit.coym_pct`` del registro vigente en cada
  año (la 217-2013 lo define así, art. 17.2 y 17.3). Si la regla da un cuadro por ubicación y nivel de tensión (la
  163-2021), cada elemento toma el de su ubicación (``ubicacion`` del elemento o, si no la trae, la del área en el
  perfil: ``pit.areas[].ubicacion``) y su nivel; un transformador, el de su mayor tensión (17.3), con un aviso si es
  elevador, porque la 163-2021 dice «lado primario». Un año sin porcentaje publicado toma el vigente en la apertura,
  con un aviso (107:RF-279). Sin cuadro en la apertura falta la regla, y un elemento sin ubicación o sin nivel en el
  cuadro es un hueco nombrado: la alternativa queda incompleta (aclaración de 107:RF-5);
- las pérdidas del flujo de **cada año del horizonte** de la comparación (art. 3.14), no solo de los años del
  diagnóstico; un año sin demanda entre dos que la tienen se interpola y los que pasan de la proyección se nombran
  (107:RF-67 a RF-69). Su valor es el del art. 11.3: la diferencia con las del primer año sin ninguna instalación, en
  potencia y en energía (factor de pérdidas del art. 21.2 con el factor de carga del 21.3), a los precios de la Barra de
  Referencia de Generación del área. El precio no es de la norma: sale de la fijación de Precios en Barra y lo declara
  el área (107:RF-70, RF-71);
- la confiabilidad según la matriz de motores (con el abierto, la potencia sin servir en el peor N-1);
- la anualidad con ``pide_economia.frc`` y el valor presente con cada flujo actualizado por su año, con la tasa
  (``pit.tasa_actualizacion``) y la vida útil (``pit.vida_util_anios``) del registro.

Lo que falta deja la alternativa **incompleta y fuera de la comparación**, nunca con un 0 (por eso no se usa
``costo_anual``, que suma como 0 lo que falta). Una regla que no obliga se usa como referencia y se dice (107:RF-8), y
una regla con pendientes en el registro (``pendientes``) se usa con un aviso que los nombra; su verificación
(``verificacion``: fecha, resultado y fuentes), si la tiene, va con la regla en el resultado (aclaración de RF-8).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from ...aplicacion import costos_fuentes
from ...aplicacion.pide_economia import frc
from ...dominio.registro_normativo import ReglaAmbigua, RegistroError, RegistroNormativo
from ...dominio.pit import PitError
from ...dominio.pit import norma as norma_pit
from .red_pandapower import enlaces
from .motores import RepartoN1, capacidad, ejecutar
from ...aplicacion.pit.red_area import RedArea

__all__ = ['Comparacion', 'ResultadoAlternativa', 'aplicar', 'evaluar']

_REGLAS = ('pit.tasa_actualizacion', 'pit.vida_util_anios', 'pit.coym_pct')
#: Los niveles de la inversión del F-205 (fila 9 de su plantilla).
NIVELES_F205 = ('MAT', 'AT', 'MAT/AT', 'AT/MT')
_HORIZONTE = 'pit.horizonte_alternativas_anios'


@dataclass
class ResultadoAlternativa:
    nombre: str
    completa: bool
    motivos: list[str] = field(default_factory=list)
    inversion: dict[str, float] = field(default_factory=dict)
    inversion_detalle: dict[str, Any] = field(default_factory=dict)
    #: COyM del primer año con COyM en el flujo, por moneda (lo que lee el resumen ejecutivo).
    coym_anual: dict[str, float] = field(default_factory=dict)
    #: COyM de cada año del flujo, por moneda, y su detalle por elemento (porcentaje, nivel, ubicación y norma).
    coym_por_anio: dict[int, dict[str, float]] = field(default_factory=dict)
    coym_detalle: list[dict[str, Any]] = field(default_factory=list)
    #: Huecos nombrados (``regla``, ``anio``, ``elemento``, ``causa``): lo que falta en la norma o en los datos.
    huecos: list[dict[str, Any]] = field(default_factory=list)
    perdidas_mw: dict[int, float] = field(default_factory=dict)
    perdidas_valor: dict[int, float] = field(default_factory=dict)
    perdidas_origen: dict[int, str] = field(default_factory=dict)
    perdidas_mwh: dict[int, float] = field(default_factory=dict)
    factor_carga: dict[int, float] = field(default_factory=dict)
    anios_faltantes: list[int] = field(default_factory=list)
    inversion_por_nivel: dict[str, dict[str, float | None]] = field(default_factory=dict)
    valor_presente_desglose: dict[str, dict[str, float]] = field(default_factory=dict)
    confiabilidad: dict[str, Any] = field(default_factory=dict)
    anualidad: dict[str, float] = field(default_factory=dict)
    valor_presente: dict[str, float] = field(default_factory=dict)
    #: Lo que incumple las normas en cada año del horizonte (107:RF-73, art. 5.9.3), con su año y su caso.
    violaciones: list[dict[str, Any]] = field(default_factory=list)
    #: ``True`` si cumple en todos los años evaluados; ``False`` si no (queda fuera de la comparación); ``None`` si no
    #: se comprobó (sin límites del estudio).
    cumple: bool | None = None
    #: Año → demanda con que se calcularon sus pérdidas: ``coincidente_sein`` (art. 3.18) o ``no_coincidente``.
    perdidas_demanda: dict[int, str] = field(default_factory=dict)


@dataclass
class Comparacion:
    motor: str
    demanda_huella: str
    reglas: dict[str, dict[str, Any]]
    alternativas: list[ResultadoAlternativa]
    orden: list[str]
    fuera_de_comparacion: list[str]
    avisos: list[str] = field(default_factory=list)
    cancelado: bool = False

    def como_dict(self) -> dict[str, Any]:
        return asdict(self)


#: 107:RF-299: la acción que cambia el estado de un elemento existente (cerrar un enlace), sin inversión.
MANIOBRA = 'maniobra'


def aplicar(red: RedArea, cambios: Iterable[Mapping[str, Any]]) -> RedArea:
    """La red con las altas y sin las bajas de una alternativa; la red de partida no cambia."""
    nueva = copy.deepcopy(red)
    for c in cambios:
        if c.get('accion') == 'baja':
            eid = str(c['elemento'])
            for tipo, lista in nueva.elementos.items():
                nueva.elementos[tipo] = [e for e in lista if e['id'] != eid]
        elif c.get('accion') == 'alta':
            e = dict(c['elemento'])
            e.setdefault('area', red.area)
            nueva.elementos.setdefault(str(e['tipo']), []).append(e)
        elif c.get('accion') == MANIOBRA:
            # 107:RF-299: un elemento que ya existe, en otro estado; ni alta ni inversión.
            e = c['elemento']
            lista = nueva.elementos.get(str(e['tipo'])) or []
            if not any(x['id'] == e['id'] for x in lista):
                raise PitError(f'maniobra en {e["id"]}: no está en la red')
            nueva.elementos[str(e['tipo'])] = [dict(e) if x['id'] == e['id'] else x for x in lista]
        else:
            raise PitError(f'cambio con acción {c.get("accion")!r}: las alternativas dan altas, bajas y maniobras')
    return nueva


def _regla(registro: RegistroNormativo, clave: str, fecha: str | None) -> dict[str, Any] | None:
    """La regla vigente, o ``None`` si el registro no la trae. Una regla ambigua (varias normas vigentes a la vez y la
    más reciente no modifica a las demás, RN-AMB) no es una regla que falte: ``ReglaAmbigua`` sube, para que la
    alternativa lo diga con las normas que la traen en vez de «falta la regla»."""
    try:
        r = registro.regla(clave, fecha)
    except ReglaAmbigua:
        raise
    except RegistroError:
        return None
    return {'clave': clave, 'valor': r.regla.valor, 'norma': r.norma.acto, 'estado': r.estado,
            'obligatoria': r.obligatoria, 'articulo_o_anexo': r.regla.articulo_o_anexo, 'pagina': r.regla.pagina,
            'vigencia_desde': r.norma.vigencia_desde, 'vigencia_hasta': r.norma.vigencia_hasta,
            'pendientes': [dict(x) for x in r.regla.pendientes],
            'verificacion': dict(r.regla.verificacion) if r.regla.verificacion else None}


def _aviso_pendientes(r: Mapping[str, Any]) -> list[str]:
    """Un aviso por cada pendiente de la regla en el registro (aclaración de 107:RF-8)."""
    valor = 'su cuadro' if isinstance(r['valor'], Mapping) else r['valor']
    return [f'{r["clave"]} = {valor} de {r["norma"]}, con un pendiente: {p["descripcion"]} (aclaración de 107:RF-8)'
            for p in r.get('pendientes') or ()]


#: Elevador: el lado primario no es el de mayor tensión (la 163-2021 dice «lado primario»; la 217-2013, «mayor»).
_ELEVADOR = 'elevador'
_TRAFOS = ('trafo2', 'trafo3')


def _kv_del_elemento(e: Mapping[str, Any], red: RedArea) -> tuple[float | None, float | None]:
    """(mayor tensión, tensión del lado primario) del elemento; ``None`` si no se sabe. Fuera de los transformadores,
    las dos son la del elemento (``kv``) o la de su barra."""
    if e.get('tipo') in _TRAFOS:
        kvs = [float(e[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(k) not in (None, '')]
        if not kvs:
            return None, None
        elevador = str(e.get('funcion') or '').strip().lower() == _ELEVADOR
        return max(kvs), (min(kvs) if elevador else max(kvs))
    if e.get('kv') not in (None, ''):
        return float(e['kv']), float(e['kv'])
    barras = {b['id']: b for b in red.de_tipo('barra')}
    for clave in ('desde', 'barra', 'hv'):
        b = barras.get(str(e.get(clave)))
        if b is not None and b.get('kv') not in (None, ''):
            return float(b['kv']), float(b['kv'])
    return None, None


def _primario_de_su_set(e: Mapping[str, Any], red: RedArea) -> float | None:
    """La mayor tensión de los transformadores de la SET del elemento: la declarada (``kv_primario``) o la del que alimenta
    su barra."""
    if e.get('kv_primario') not in (None, ''):
        return float(e['kv_primario'])
    barra = str(e.get('barra') or '')
    return max((float(t['vn_hv_kv']) for tipo in _TRAFOS for t in red.de_tipo(tipo)
                if barra and barra in (str(t.get('mv')), str(t.get('lv')))), default=None)


def _nivel(kv: float, niveles: Iterable[Mapping[str, Any]], e: Mapping[str, Any]) -> tuple[str | None, str]:
    """El nivel del cuadro en que cae ``kv``, o ``None`` con la causa: fuera de los rangos, o un nivel que el cuadro
    reserva a las celdas de alimentadores de MT dentro de las SET y el elemento no lo es."""
    for n in niveles:
        desde, hasta = n.get('kv_desde'), n.get('kv_hasta')
        if desde is not None and (kv < desde or (kv == desde and not n.get('desde_incluido'))):
            continue
        if hasta is not None and (kv > hasta or (kv == hasta and not n.get('hasta_incluido'))):
            continue
        celda_mt = (e.get('tipo') == 'celda' and bool(e.get('set'))
                    and str(e.get('funcion') or '').strip().lower() == 'alimentador')
        if n.get('solo') == 'celda_alimentador_mt_en_set' and not celda_mt:
            return None, (f'{kv:g} kV es del nivel {n["nivel"]}, que el cuadro da solo para celdas de alimentadores '
                          'de MT dentro de las SET')
        return str(n['nivel']), ''
    return None, f'{kv:g} kV no cae en ningún nivel de tensión del cuadro'


def _pct_del_elemento(valor: Any, e: Mapping[str, Any], red: RedArea, ubicacion: str
                      ) -> tuple[float | None, dict[str, Any], str, str]:
    """(porcentaje, detalle, causa si falta, aviso). Un número vale para todos los elementos; un cuadro, según la
    ubicación y el nivel de tensión del elemento."""
    if not isinstance(valor, Mapping):
        return float(valor), {}, '', ''
    zona = str(e.get('ubicacion') or ubicacion or '').strip().lower()
    porcentajes = valor.get('porcentajes') or {}
    if not zona:
        return None, {}, ('sin ubicación geográfica (costa, sierra o selva): ni el elemento («ubicacion») ni el área '
                          '(pit.areas[].ubicacion del perfil) la declaran, y no se supone'), ''
    if zona not in porcentajes:
        return None, {}, f'la ubicación «{zona}» no está en el cuadro ({sorted(porcentajes)})', ''
    mayor, primario = _kv_del_elemento(e, red)
    if mayor is None:
        return None, {}, 'sin tensión nominal: no se sabe su nivel en el cuadro', ''
    niveles = valor.get('niveles') or ()
    nivel, causa = _nivel(mayor, niveles, e)
    de_la_set = ''
    if nivel is None and e.get('tipo') in ('celda', 'compensacion'):
        # 107:RF-291: la celda de media de un transformador, la de medición y un banco no son de un alimentador: son de la
        # transformación de su SET, y el cuadro la mide por el lado primario. Sin esto, ninguna obra con un banco tenía COyM.
        primario_set = _primario_de_su_set(e, red)
        if primario_set is not None:
            nivel, _ = _nivel(primario_set, niveles, e)
        if nivel is not None:
            de_la_set = (f'{e["tipo"]} de {mayor:g} kV: su COyM es el del nivel del lado primario de su SET, '
                         f'{primario_set:g} kV ({nivel}), según la nota (**) de la RCD 163-2021-OS/CD; la (*) deja la media '
                         'solo para las celdas de alimentadores')
    if nivel is None:
        return None, {}, causa, ''
    pct = float(porcentajes[zona][nivel])
    detalle = {'ubicacion': zona, 'nivel': nivel, 'kv': mayor,
               'codigo': ((valor.get('codigos') or {}).get(zona) or {}).get(nivel)}
    aviso = de_la_set
    if e.get('tipo') in _TRAFOS and primario != mayor:
        # El nivel del primario, como lo leería la nota (**): sin la restricción de las celdas de MT.
        nivel_p, _ = _nivel(primario, [{k: v for k, v in n.items() if k != 'solo'} for n in niveles], e)
        pct_p = porcentajes[zona].get(nivel_p) if nivel_p else None
        segun_163 = f'{primario:g} kV, {nivel_p or "sin nivel en el cuadro"}' + (
            f', {float(pct_p):g} %' if pct_p is not None else '')
        aviso = (f'{e["id"]}: transformador elevador; se toma el nivel de su mayor tensión ({mayor:g} kV, {nivel}, '
                 f'{pct:g} %) según el art. 17.3 de la RCD 217-2013-OS/CD, y la nota (**) de la RCD 163-2021-OS/CD '
                 f'dice «lado primario» ({segun_163}): discrepancia entre las dos normas')
        detalle['aviso'] = aviso
    return pct, detalle, '', aviso


def _coym(res: ResultadoAlternativa, cambios: Iterable[Mapping[str, Any]], red: RedArea,
          registro: RegistroNormativo, anios: list[int], ubicacion: str, apertura: Mapping[str, Any]
          ) -> tuple[list[dict[str, Any]], list[str]]:
    """COyM de cada año del flujo, elemento por elemento (aclaración de 107:RF-5). Devuelve las reglas usadas y los
    avisos; lo que falta va a ``res.huecos`` y a ``res.motivos``.

    107:RF-279: un año sin cuadro publicado toma ``apertura``, el vigente al abrir el estudio. Osinergmin fija los
    porcentajes cada seis años y el valor presente mira diez: exigir uno publicado para cada año dejaba sin costo
    cualquier obra (23-12: siete años con obras que cumplían y ninguna elegida)."""
    elementos = {str(c['elemento']['id']): c['elemento'] for c in cambios if c.get('accion') == 'alta'}
    oficiales = (res.inversion_detalle.get('oficial') or {}).get('valorados') or ()
    ci = [(str(x['elemento']), float(x['costo']), x['moneda'])
          for x in [*oficiales, *(res.inversion_detalle.get('empresa') or ())]]
    usadas: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    prorrogados: list[int] = []

    def hueco(anio: int, elemento: str | None, causa: str) -> None:
        res.huecos.append({'regla': 'pit.coym_pct', 'anio': anio, 'elemento': elemento, 'causa': causa})
        donde = f'{anio}' + (f', {elemento}' if elemento else '')
        res.motivos.append(f'pit.coym_pct ({donde}): {causa}')

    # El COyM entra en el flujo desde el año 1 (11.3 de la 217-2013); con un solo año, el de ese año.
    for anio in (anios[1:] or anios):
        # Publicado todo el año y con el mismo cuadro; si no, el vigente en la apertura (RF-279). Dos cuadros publicados
        # en el mismo año no se prorratean.
        ini = _regla(registro, 'pit.coym_pct', f'{anio}-01-01')
        fin = _regla(registro, 'pit.coym_pct', f'{anio}-12-31')
        if ini is None or fin is None:
            ini = fin = apertura
            prorrogados.append(anio)
        if ini['norma'] != fin['norma']:
            hueco(anio, None, f'el año cambia de cuadro de COyM ({ini["norma"]} y {fin["norma"]}): prorratearlos no lo '
                              'dice la norma')
            continue
        usadas[ini['norma']] = ini
        por_moneda: dict[str, float] = {}
        for eid, costo, moneda in ci:
            pct, detalle, causa, aviso = _pct_del_elemento(ini['valor'], elementos.get(eid, {'id': eid}), red,
                                                           ubicacion)
            if pct is None:
                hueco(anio, eid, causa)
                continue
            if aviso and aviso not in avisos:
                avisos.append(aviso)
            coym = costo * pct / 100
            por_moneda[moneda] = por_moneda.get(moneda, 0.0) + coym
            res.coym_detalle.append({'anio': anio, 'elemento': eid, 'ci': costo, 'moneda': moneda, 'pct': pct,
                                     'coym': coym, 'norma': ini['norma'], **detalle})
        res.coym_por_anio[anio] = por_moneda
    if prorrogados:
        avisos.append(f'el COyM de {", ".join(map(str, prorrogados))} usa el cuadro vigente en la apertura del estudio '
                      f'({apertura["norma"]}, hasta el {apertura["vigencia_hasta"]}): no hay porcentaje publicado para esos '
                      'años (art. 17.3 de la RCD 217-2013)')
    return list(usadas.values()), avisos


def _inversion(cambios, tablas) -> tuple[dict[str, float], dict[str, Any], list[str]]:
    oficiales, motivos, empresa = [], [], []
    for c in cambios:
        if c.get('accion') != 'alta' or c.get('sin_inversion'):
            continue                                       # 107:RF-288: una barra del modelo o un traslado no se compra
        e = c['elemento']
        if c.get('modulo_pit'):
            m = c['modulo_pit']
            if not m.get('moneda'):
                motivos.append(f'{e["id"]}: el módulo del libro CAPEX no dice su moneda')
                continue
            empresa.append({'elemento': e['id'], 'costo': float(m['costo']), 'moneda': m['moneda'],
                            'fuente': 'libro CAPEX de la empresa (no oficial)', 'descripcion': m.get('descripcion'),
                            'huella': str(m.get('huella') or '')})
        elif c.get('costo'):
            oficiales.append({'elemento': e['id'], 'ambito': 'transmision', **c['costo']})
        else:
            motivos.append(f'{e["id"]}: sin costo declarado (ni módulo estándar ni módulo del libro CAPEX)')
    detalle: dict[str, Any] = {'empresa': empresa}
    total: dict[str, float] = {}
    if oficiales:
        if 'transmision' not in tablas:
            motivos.append('sin fuente de costos de transmisión para los módulos estándar')
        else:
            v = costos_fuentes.valorar_obra(oficiales, {'transmision': tablas['transmision']})
            detalle['oficial'] = v
            motivos += [f'{x["elemento"]}: {x["motivo"]}' for x in v['sin_costo']]
            for moneda, monto in v['total_por_moneda'].items():
                total[moneda] = total.get(moneda, 0.0) + monto
    for x in empresa:
        total[x['moneda']] = total.get(x['moneda'], 0.0) + x['costo']
    if len(total) > 1:
        motivos.append(f'la inversión está en {sorted(total)}: sumarlas exigiría un tipo de cambio no declarado')
    return total, detalle, motivos


def _nivel_regulatorio(kv: float | None, niveles: Mapping[str, Iterable[float]]) -> str | None:
    """El nivel (MAT, AT, MT) de una tensión de la regla del art. 12.1.1; una tensión que no está en la lista no se
    clasifica por aproximación (la misma lectura que el F-001)."""
    if kv is None:
        return None
    return next((n for n, kvs in niveles.items() if any(math.isclose(kv, float(v), rel_tol=1e-3) for v in kvs)), None)


def con_tension_nominal(e: Mapping[str, Any], red: RedArea, *, padre: Mapping[str, Any] | None = None, lado: str = '',
                        barras: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """107:RF-350: el elemento con la tensión nominal de las barras a las que se conecta, no la de su placa: un transformador
    de 210/62,3/10,3 kV está en 220/60/10, y con la de placa no caía en ningún nivel de la norma y su inversión se quedaba
    fuera del reparto. Una celda toma la del lado (``lado``) de su transformador o su línea (``padre``)."""
    if barras is None:
        barras = {str(b['id']): b for b in red.de_tipo('barra')}

    def kv(quien: Mapping[str, Any], clave: str) -> Any:
        return (barras.get(str(quien.get(clave))) or {}).get('kv')
    out = dict(e)
    if e.get('tipo') in _TRAFOS:
        for clave, devanado in (('hv', 'vn_hv_kv'), ('mv', 'vn_mv_kv'), ('lv', 'vn_lv_kv')):
            if e.get(devanado) not in (None, '') and kv(e, clave) not in (None, ''):
                out[devanado] = float(kv(e, clave))
        kvs = [float(out[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if out.get(k) not in (None, '')]
        if kvs:
            out['kv'] = max(kvs)
    elif lado and padre is not None and kv(padre, lado) not in (None, ''):
        out['kv'] = float(kv(padre, lado))
    return out


def _nivel_f205(e: Mapping[str, Any], red: RedArea, niveles: Mapping[str, Iterable[float]]) -> tuple[str | None, str]:
    """El nivel del F-205 de un elemento nuevo y, si no lo tiene, por qué. La transformación va por la pareja de
    niveles de sus devanados (MAT/MT cuenta en AT/MT, art. 19.6); las celdas de MT, en AT/MT (nota (3) del F-205)."""
    if e.get('tipo') in _TRAFOS:
        kvs = [float(e[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(k) not in (None, '')]
        nivs = [_nivel_regulatorio(k, niveles) for k in sorted(kvs, reverse=True)]
        # Con un devanado de AT, el de MAT es MAT/AT aunque lleve un terciario en media (19.6), como en el F-302 y el F-306.
        if nivs and nivs[0] == 'MAT' and ('AT' in nivs or nivs[-1] == 'MAT'):
            return 'MAT/AT', ''
        if nivs and nivs[0] in ('MAT', 'AT') and nivs[-1] == 'MT':
            return 'AT/MT', ''
        return None, f'devanados de {kvs} kV sin pareja MAT/AT ni AT/MT en los niveles del art. 12.1.1'
    kv = _kv_del_elemento(e, red)[0]
    nivel = _nivel_regulatorio(kv, niveles)
    if nivel == 'MT' and e.get('tipo') in ('celda', 'compensacion'):    # el banco es de la SET, como sus celdas (RF-291)
        return 'AT/MT', ''
    if nivel in ('MAT', 'AT'):
        return nivel, ''
    return None, f'{kv} kV no es una tensión MAT ni AT del art. 12.1.1'


def _inversion_por_nivel(res: ResultadoAlternativa, cambios: Iterable[Mapping[str, Any]], red: RedArea,
                         niveles: Mapping[str, Iterable[float]]) -> None:
    """La inversión de la alternativa por nivel del F-205; un elemento sin nivel va a ``huecos`` y no se reparte."""
    elementos = {str(c['elemento']['id']): c['elemento'] for c in cambios if c.get('accion') == 'alta'}
    oficiales = (res.inversion_detalle.get('oficial') or {}).get('valorados') or ()
    for x in [*oficiales, *(res.inversion_detalle.get('empresa') or ())]:
        eid, moneda = str(x['elemento']), x['moneda']
        por = res.inversion_por_nivel.setdefault(moneda, {n: 0.0 for n in NIVELES_F205})
        base, _, lado = eid.rpartition('/celda ')
        nominal = con_tension_nominal(elementos.get(eid, {'id': eid}), red, padre=elementos.get(base), lado=lado)
        nivel, causa = _nivel_f205(nominal, red, niveles)
        if nivel is None:
            res.huecos.append({'regla': norma_pit.NIVELES, 'anio': None, 'elemento': eid, 'causa': causa})
            continue
        por[nivel] = (por[nivel] or 0.0) + float(x['costo'])


def _precios_validos(precios: Mapping[str, Any] | None) -> tuple[dict[str, Any] | None, str]:
    """Los precios en la Barra de Referencia de Generación del área (art. 11.3) o lo que les falta. Son de la
    fijación de Precios en Barra vigente, no de la norma: los declara el área en el perfil."""
    donde = 'pit.areas[].precios_barra_referencia'
    if not precios:
        return None, (f'el área no declara sus precios en la Barra de Referencia de Generación ({donde}): las pérdidas '
                      'no se valoran (art. 11.3 de la RCD 217-2013) y se comparan en MW')
    faltan = [k for k in ('moneda', 'potencia_kw_mes', 'energia_kwh') if precios.get(k) in (None, '')]
    if faltan:
        return None, f'{donde} no trae {faltan}: las pérdidas no se valoran'
    try:
        p, e = float(precios['potencia_kw_mes']), float(precios['energia_kwh'])
    except (TypeError, ValueError):
        return None, f'{donde}: los precios tienen que ser números'
    if p < 0 or e < 0 or not (math.isfinite(p) and math.isfinite(e)):
        return None, f'{donde}: precios imposibles ({p}, {e})'
    return {**precios, 'potencia_kw_mes': p, 'energia_kwh': e}, ''


def _precios_en(precios: Mapping[str, Any] | None, monedas: Iterable[str]) -> dict[str, Any] | None:
    """107:RF-294: los precios en barra en la moneda de la inversión, con el tipo de cambio de su transcripción (cuántas
    unidades de la moneda de los precios vale una de la inversión); None si no se pueden sumar."""
    monedas = set(monedas)
    if precios is None or not monedas or precios['moneda'] in monedas:
        return dict(precios) if precios is not None else None
    tc = precios.get('tipo_cambio') or {}
    if monedas != {tc.get('moneda')}:
        return None
    return {**precios, 'moneda': tc['moneda'], 'potencia_kw_mes': precios['potencia_kw_mes'] / tc['valor'],
            'energia_kwh': precios['energia_kwh'] / tc['valor']}


def _factores_de_carga(anios: list[int], demanda: Mapping[int, Mapping[str, tuple]],
                       factor_carga: float | Mapping[int, float] | None,
                       energia_mwh: Mapping[int, float] | None) -> tuple[dict[int, float], str, str]:
    """(FC por año, aviso, falta). El FC sale de la proyección (art. 21.3: E / (Pmax · T)); sin la energía, del que
    declara el área, con aviso; un año sin FC entre dos que lo tienen se interpola como sus pérdidas."""
    if energia_mwh:
        fc: dict[int, float] = {}
        for a in anios:
            cargas = demanda.get(a)
            if a not in energia_mwh or not cargas:
                continue
            try:
                fc[a] = norma_pit.factor_de_carga(float(energia_mwh[a]), sum(p for p, _ in cargas.values()), a)
            except ValueError as exc:
                return {}, '', f'factor de carga del año {a}: {exc}'
        aviso = ''
    elif factor_carga is None:
        return {}, '', ('sin factor de carga: la proyección no trae la energía de cada año (art. 21.3 de la RCD '
                        '217-2013) y el área no lo declara (pit.areas[].factor_carga); las pérdidas no se valoran')
    elif isinstance(factor_carga, Mapping):
        fc = {int(a): float(v) for a, v in factor_carga.items()}
        aviso = ('factor de carga declarado en el área (pit.areas[].factor_carga) por año, no calculado de la '
                 'energía proyectada (art. 21.3)')
    else:
        fc = {a: float(factor_carga) for a in anios}
        aviso = (f'factor de carga {float(factor_carga):g} declarado en el área (pit.areas[].factor_carga) para todos '
                 'los años, no calculado de la energía proyectada de cada año (art. 21.3)')
    fuera = [a for a, v in fc.items() if not 0 < v <= 1]
    if fuera:
        return {}, '', f'factor de carga fuera de (0, 1] en {sorted(fuera)}: las pérdidas no se valoran'
    completos, _, faltan = norma_pit.interpolar(fc, anios)
    if faltan:
        return {}, '', f'sin factor de carga para los años {faltan}: las pérdidas no se valoran'
    return completos, aviso, ''


def _huella(datos: Any) -> str:
    return hashlib.sha256(json.dumps(datos, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def reglas_de_la_comparacion(registro: RegistroNormativo, fecha: str | None
                             ) -> tuple[dict[str, dict[str, Any]], dict[str, str], dict[str, Any], list[str]]:
    """(reglas vigentes, las ambiguas con su texto, las citadas, avisos) con que se comparan las alternativas o los planes."""
    # 107:RF-20: la comparación dentro del horizonte de la norma (3.14), y sus reglas citadas (5.9.3, 11.3, 17.2, 24.2).
    citadas, avisos = norma_pit.reglas_citadas(registro, fecha)
    reglas, ambiguas = {}, {}
    for c in _REGLAS + (norma_pit.FACTOR_PERDIDAS, norma_pit.NIVELES) + tuple(citadas) + (norma_pit.N1,):
        try:
            r = _regla(registro, c, fecha)
        except ReglaAmbigua as exc:
            ambiguas[c] = str(exc)  # justificado: se nombra en los motivos de cada alternativa (RN-AMB)
            continue
        if r is not None:
            reglas[c] = r
    return reglas, ambiguas, citadas, avisos


def evaluar(red: RedArea, alternativas: Iterable[Mapping[str, Any]], demanda: Mapping[int, Mapping[str, tuple]],
            anios: Iterable[int], registro: RegistroNormativo, tablas: Mapping[str, Any], *,
            fecha: str | None = None, motor: str = 'abierto', cancel: threading.Event | None = None,
            ubicacion: str = '', precios_barra: Mapping[str, Any] | None = None,
            factor_carga: float | Mapping[int, float] | None = None,
            energia_mwh: Mapping[int, float] | None = None,
            limites: Mapping[str, Mapping[str, Any]] | None = None, tension: Mapping[str, Any] | None = None,
            demanda_perdidas: Mapping[int, Mapping[str, tuple]] | None = None,
            tipos_n1: Sequence[str] | None = None, n1: RepartoN1 | None = None) -> Comparacion:
    """Evalúa las alternativas con la misma demanda y el mismo motor, y las ordena por valor presente.

    ``ubicacion`` es la del área en el perfil (``pit.areas[].ubicacion``: costa, sierra o selva), para el cuadro del
    COyM; un elemento que declare la suya la usa en su lugar. Sin ninguna de las dos, el COyM por cuadro es un hueco.

    Las pérdidas se valoran (art. 11.3) con ``precios_barra`` (los de la Barra de Referencia de Generación del área:
    ``moneda``, ``potencia_kw_mes`` y ``energia_kwh``, de la fijación de Precios en Barra vigente) y el factor de carga
    de cada año: de ``energia_mwh`` (la energía proyectada del área por año, art. 21.3) o, sin ella, ``factor_carga``
    (el que declara el área, uno o uno por año). Lo que falte se nombra y las pérdidas se comparan en MW.

    Con ``limites`` (los de ``diagnostico.limites_del_estudio``) y ``tension`` (``diagnostico.limites_de_tension``),
    cada alternativa se verifica en **cada año** del horizonte con flujo, en el caso base y en el N-1 que exige la norma,
    con el mismo criterio del diagnóstico; la que incumple en algún año queda fuera de la comparación (art. 5.9.3,
    107:RF-73). ``demanda_perdidas`` (año → barra → (P, Q) coincidente con la máxima del SEIN, del F-122) es la demanda
    del flujo de las pérdidas (art. 3.18, 107:RF-74); un año sin ella usa la no coincidente y se dice.

    ``tipos_n1``: lo que saca de servicio el N-1 si el estudio lo declara (107:RF-275; con ``limites``, sale de ellos), y
    ``n1``, quien calcula las contingencias (107:RF-272)."""
    from .diagnostico import caso as _caso, con_no_coincidente, limites_n1, tipos_n1 as _tipos_n1
    tipos_n1 = tuple(tipos_n1 or _tipos_n1(limites))
    n1 = n1 if n1 is not None else RepartoN1()
    norma = norma_pit
    anios, avisos_norma = norma.anios_de_alternativas(registro, anios, fecha)
    reglas, ambiguas, citadas, avisos_citadas = reglas_de_la_comparacion(registro, fecha)
    # 107:RF-67: el flujo de todos los años del horizonte (3.14), no solo los del diagnóstico (5.9.4: 1-5, 8 y 10); los
    # pedidos sin demanda siguen dejando la alternativa incompleta, los demás se interpolan (RF-68) o faltan (RF-69).
    horizonte = norma.anios_del_horizonte(registro, anios, fecha)
    con_demanda = [a for a in horizonte if demanda.get(a)]
    ultimo = max(con_demanda) if con_demanda else (anios[-1] if anios else None)
    evaluados = [a for a in horizonte if ultimo is not None and a <= ultimo]
    faltan = [a for a in horizonte if a not in evaluados]
    comp = Comparacion(motor, _huella({a: demanda.get(a) for a in evaluados}), reglas, [], [], [])
    comp.avisos += avisos_norma + avisos_citadas
    if faltan:
        comp.avisos.append(f'la comparación cubre de {evaluados[0]} a {evaluados[-1]}: faltan los años {faltan[0]} a '
                           f'{faltan[-1]} del horizonte de {len(horizonte)} años (art. 3.14 de la RCD 217-2013), sin '
                           'demanda proyectada; pídalos con su proyección')
    solo_citadas = set(citadas) | {norma.N1, norma.NIVELES}  # se citan, acotan el N-1 o reparten la inversión
    for clave, r in sorted(reglas.items()):
        if not r['obligatoria'] and clave not in solo_citadas:
            comp.avisos.append(f'{clave} = {r["valor"]} de {r["norma"]} ({r["estado"]}) se usa como referencia, '
                               'no como obligatoria (107:RF-8)')
    for clave in ('pit.tasa_actualizacion', 'pit.vida_util_anios'):
        if clave in reglas:
            comp.avisos += _aviso_pendientes(reglas[clave])
    # 107:RF-70, RF-71: lo que hace falta para valorar las pérdidas como dice el 11.3; lo que falte se nombra.
    precios, falta_precios = _precios_validos(precios_barra)
    fc, aviso_fc, falta_fc = _factores_de_carga(evaluados, demanda, factor_carga, energia_mwh)
    faltas = [falta_precios, falta_fc]
    if norma.FACTOR_PERDIDAS not in reglas:
        faltas.append(f'el registro no trae {norma.FACTOR_PERDIDAS} (art. 21.2 de la RCD 217-2013): las pérdidas de '
                      'energía no se calculan ni se valoran')
    # 107:RF-74, art. 3.18: las pérdidas, del flujo con la demanda coincidente con la máxima del SEIN (F-122); un año
    # sin ella, con la no coincidente del diagnóstico, y se dice.
    sein = {int(a): dict(v) for a, v in (demanda_perdidas or {}).items() if v}
    sin_sein = [a for a in evaluados if demanda.get(a) and a not in sein]
    if sin_sein:
        comp.avisos.append(f'las pérdidas de {", ".join(map(str, sin_sein))} salen de la demanda no coincidente: sin la '
                           'coincidente con la máxima demanda del SEIN (F-122) de esos años no se cumple el art. 3.18 '
                           'de la RCD 217-2013')
    if limites is None:
        comp.avisos.append('sin los límites del estudio no se verifica el cumplimiento de cada alternativa en cada año '
                           'del horizonte (art. 5.9.3 de la RCD 217-2013): el N-1 se mide solo en los años de la '
                           'programación')
    base_mw = None
    if evaluados and demanda.get(evaluados[0]):
        # 11.3: las pérdidas «del primer año de dicho horizonte sin la implementación de ninguna instalación».
        sin_obras = ejecutar('flujo', red, sein.get(evaluados[0]) or demanda[evaluados[0]], motor=motor)['resultado']
        if sin_obras.converge:
            base_mw = sin_obras.perdidas_mw
        else:
            faltas.append(f'el flujo del año {evaluados[0]} sin ninguna instalación no converge ({sin_obras.mensaje}): '
                          'sin él no hay diferencia de pérdidas (art. 11.3)')
    faltas = [f for f in faltas if f]
    comp.avisos += faltas
    if aviso_fc and not faltas:
        comp.avisos.append(aviso_fc)
    valorar_perdidas = not faltas
    conf = capacidad(motor, 'confiabilidad')
    nombres = set()
    for alt in alternativas:
        if cancel is not None and cancel.is_set():
            comp.cancelado = True
            comp.avisos.append('evaluación cancelada entre alternativas')
            break
        nombre = str(alt['nombre'])
        if nombre in nombres:
            raise PitError(f'la alternativa {nombre!r} está dos veces')
        nombres.add(nombre)
        cambios = list(alt.get('cambios') or ())
        res = ResultadoAlternativa(nombre, True)
        res.inversion, res.inversion_detalle, motivos = _inversion(cambios, tablas)
        res.motivos += motivos
        res.motivos += [ambiguas[c] if c in ambiguas else f'falta la regla {c} en el registro normativo'
                        for c in _REGLAS if c not in reglas]
        if norma.NIVELES in reglas:
            _inversion_por_nivel(res, cambios, red, reglas[norma.NIVELES]['valor'])
        red_alt = aplicar(red, cambios)
        if 'pit.coym_pct' in reglas and not motivos:
            usadas, avisos = _coym(res, cambios, red_alt, registro, evaluados, ubicacion,
                                   reglas['pit.coym_pct'])
            for r in usadas:
                comp.avisos += [a for a in _aviso_pendientes(r) if a not in comp.avisos]
            comp.avisos += [a for a in avisos if a not in comp.avisos]
        peor = 0.0
        calculadas: dict[int, float] = {}
        for anio in evaluados:
            cargas = demanda.get(anio)
            if not cargas:
                if anio in anios:
                    res.motivos.append(f'el año {anio} no tiene demanda: la alternativa no se evalúa en él')
                continue
            base = ejecutar('flujo', red_alt, cargas, motor=motor)['resultado']
            if not base.converge:
                res.motivos.append(f'el flujo del año {anio} no converge: {base.mensaje}')
                continue
            if anio in sein:
                rp = ejecutar('flujo', red_alt, sein[anio], motor=motor)['resultado']
                if not rp.converge:
                    res.motivos.append(f'el flujo del año {anio} con la demanda coincidente con el SEIN no converge: '
                                       f'{rp.mensaje}')
                    continue
                calculadas[anio], res.perdidas_demanda[anio] = rp.perdidas_mw, 'coincidente_sein'
            else:
                calculadas[anio], res.perdidas_demanda[anio] = base.perdidas_mw, 'no_coincidente'
            if limites is None and anio not in anios:
                continue  # sin límites, el N-1 se mide en los años de la programación (5.9.4), como el diagnóstico
            if limites is not None:
                # 107:RF-73, art. 5.9.3: «cumplir durante todo el horizonte de 10 años con las normas vigentes».
                incompletos = set(red_alt.incompletos)
                res.violaciones += [{**v, 'anio': anio, 'caso': 'base'}
                                    for v in con_no_coincidente(_caso('base', base, limites, incompletos, tension), limites,
                                                                red_alt, registro, anio).violaciones]
            candidatos = [e['id'] for t in tipos_n1 for e in red_alt.de_tipo(t)]
            exigen, aviso_n1 = norma.elementos_con_n1(registro, base.flujos, candidatos, fecha, enlaces(red_alt),
                                                            base.extremos)
            if aviso_n1 and aviso_n1 not in comp.avisos:
                comp.avisos.append(aviso_n1)
            for eid, r in zip(exigen, n1(red_alt, cargas, motor, exigen)):
                peor = max(peor, r.p_sin_servir_mw if r.converge else float('inf'))
                if limites is not None:
                    caso = _caso(f'N-1 {eid}', r, limites_n1(limites, red_alt), set(red_alt.incompletos), tension,
                                 n_1=True)
                    res.violaciones += [{**v, 'anio': anio, 'caso': caso.caso} for v in caso.violaciones]
                    if not r.converge:
                        res.violaciones.append({'elemento': eid, 'magnitud': 'n_1_no_converge', 'valor': None,
                                                'limite': None, 'anio': anio, 'caso': caso.caso})
        res.perdidas_mw, res.perdidas_origen, sin_perdidas = norma.interpolar(calculadas, evaluados)
        for anio in sin_perdidas:
            if not any(f'año {anio} ' in m for m in res.motivos):
                res.motivos.append(f'el año {anio} no tiene pérdidas calculadas ni entre dos años con flujo')
        res.anios_faltantes = list(faltan)
        res.huecos += [{'regla': _HORIZONTE, 'anio': a, 'elemento': None,
                        'causa': 'sin demanda proyectada: el año no entra en la comparación'} for a in faltan]
        en_moneda = _precios_en(precios, res.inversion)
        moneda_ok = en_moneda is not None
        if valorar_perdidas and not moneda_ok:
            aviso = (f'los precios en barra están en {precios["moneda"]} y la inversión de {nombre} en '
                     f'{sorted(res.inversion)}: sin tipo de cambio declarado sus pérdidas no se valoran')
            comp.avisos.append(aviso)
        if valorar_perdidas and moneda_ok and base_mw is not None:
            coef = reglas[norma.FACTOR_PERDIDAS]['valor']
            a0 = evaluados[0]
            e0 = base_mw * norma.factor_de_perdidas(fc[a0], coef) * norma.horas_del_anio(a0)
            for anio, mw in res.perdidas_mw.items():
                res.factor_carga[anio] = fc[anio]
                res.perdidas_mwh[anio] = mw * norma.factor_de_perdidas(fc[anio], coef) * norma.horas_del_anio(anio)
                # 11.3: la diferencia con el primer año sin instalación, en potencia (12 meses) y en energía.
                res.perdidas_valor[anio] = ((mw - base_mw) * 1000 * 12 * en_moneda['potencia_kw_mes']
                                            + (res.perdidas_mwh[anio] - e0) * 1000 * en_moneda['energia_kwh'])
        res.confiabilidad = {'motor': motor, 'alcance': conf.alcance, 'texto': conf.texto,
                             'p_sin_servir_peor_n_1_mw': peor}
        if limites is not None:
            res.cumple = not res.violaciones
            if not res.cumple:
                anios_mal = sorted({v['anio'] for v in res.violaciones})
                comp.avisos.append(f'{nombre} no cumple las normas en {anios_mal} ({len(res.violaciones)} '
                                   'incumplimientos): queda fuera de la comparación (art. 5.9.3 de la RCD 217-2013)')
        if not res.motivos:
            tasa = float(reglas['pit.tasa_actualizacion']['valor'])
            vida = int(reglas['pit.vida_util_anios']['valor'])
            a0 = evaluados[0]
            primero = (evaluados[1:] or evaluados)[0]
            for moneda, ci in res.inversion.items():
                res.coym_anual[moneda] = res.coym_por_anio[primero].get(moneda, 0.0)
                res.anualidad[moneda] = ci * frc(tasa, vida)
                # Año 0: la inversión y las pérdidas de ese año; desde el 1, COyM y pérdidas (11.3 de la 217-2013). Cada
                # flujo se actualiza por su año, no por su lugar en la lista (revisión de la Norma Tarifas, 2026-12-08).
                perdidas = sum(res.perdidas_valor.get(a, 0.0) / (1 + tasa) ** (a - a0) for a in evaluados)
                coym = sum(res.coym_por_anio[a].get(moneda, 0.0) / (1 + tasa) ** (a - a0) for a in evaluados[1:])
                res.valor_presente_desglose[moneda] = {'inversion': ci, 'coym': coym, 'perdidas': perdidas,
                                                       'total': ci + coym + perdidas, 'anio_inicial': a0}
                res.valor_presente[moneda] = ci + coym + perdidas
        res.completa = not res.motivos
        comp.alternativas.append(res)
    # 5.9.3: solo compite la que, además de estar completa, cumple durante todo el horizonte.
    completas = [a for a in comp.alternativas if a.completa and a.cumple is not False]
    monedas = {m for a in completas for m in a.valor_presente}
    if len(monedas) > 1:
        comp.avisos.append(f'las alternativas completas están en {sorted(monedas)}: no se ordenan sin tipo de cambio')
        comp.orden = []
    else:
        moneda = next(iter(monedas), None)
        comp.orden = [a.nombre for a in sorted(completas, key=lambda a: (a.valor_presente.get(moneda, 0.0), a.nombre))]
    comp.fuera_de_comparacion = [a.nombre for a in comp.alternativas if not a.completa or a.cumple is False]
    return comp


# 002:RF-3 (09-12): los nombres que usan otros módulos, públicos; el privado queda para este.
kv_del_elemento = _kv_del_elemento
pct_del_elemento = _pct_del_elemento
huella_de_demanda = _huella                 # 107:RF-323: la comparación de los planes
inversion_por_nivel = _inversion_por_nivel
coym_de_cambios = _coym                       # 107:RF-297: las piezas del valor presente, para los planes
factores_de_carga = _factores_de_carga
inversion_de_cambios = _inversion
precios_en = _precios_en
precios_validos = _precios_validos
regla_vigente = _regla                       # 107:RF-196: el cuadro «COYM» de las hojas del expediente

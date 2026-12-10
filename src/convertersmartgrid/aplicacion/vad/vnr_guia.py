"""VNR según la «Guía de Elaboración del VNR de las Instalaciones de Distribución Eléctrica» (RCD 232-2017-OS/CD;
spec 108, RF-21 a RF-25).

El VNR adaptado es la entrada de la anualidad del VAD: VNR = MIE × CEIE + MINE × CINE (art. 17.2). Este módulo arma
sus piezas en el orden de la Guía, y cada número sale del registro normativo (``config/normativa/rcd_232_2017.json``):

- **Zonificación** (art. 22, :func:`zonificar`): cuadrículas UTM de 1000, 500 y 250 m alineadas a múltiplos de mil; la
  densidad de cada una es la suma de la máxima demanda de sus SED (de la empresa y de terceros, del año previo a la
  fijación) entre su área. Las de «Muy Alta» quedan fijas en cada nivel; el resto se subdivide. En las de 250 m se
  asignan las cinco zonas de la Tabla N° 1; la cuadrícula cuya zona difiere de TODAS las que la rodean adopta la
  predominante (si hay empate, no hay predominante y conserva la suya); las de densidad cero se eliminan. Mapa de MT
  con todas las SED y de BT con las de uso no industrial (art. 22.8).
- El alumbrado público se asigna a su SED con el factor de carga y el de coincidencia del art. 22.3
  (:func:`demanda_de_alumbrado`).
- Un punto fuera de toda cuadrícula está en Zona de Baja Densidad (art. 23.2, :meth:`Zonificacion.zona_en`).
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from itertools import pairwise
from pathlib import Path
from typing import Literal

from ...dominio.registro_normativo import RegistroNormativo

REGLA_ZONAS = 'vnr.zonas.densidad'
REGLA_LADOS = 'vnr.cuadricula.lados_m'
REGLA_FC_AP = 'vnr.ap.factor_carga'
REGLA_FCOINC_AP = 'vnr.ap.factor_coincidencia'
ZONA_FUERA = 'Baja'  # art. 23.2: las porciones de red fuera de toda cuadrícula, en Zona de Baja Densidad
HORAS_ANIO = 8760.0

Mapa = Literal['MT', 'BT']


class VnrGuiaError(ValueError):
    """Un dato que la Guía no permite usar tal como llega: se dice cuál y por qué."""


@dataclass(frozen=True)
class SedZonificable:
    """Una SED para la zonificación: sus coordenadas UTM (m), su máxima demanda (kW, del año previo a la fijación) y su
    uso. ``alumbrado_kw`` es la demanda del AP ya asignada a la SED (:func:`demanda_de_alumbrado`)."""

    codigo: str
    x: float
    y: float
    md_kw: float
    industrial: bool = False
    tercero: bool = False
    alumbrado_kw: float = 0.0

    @property
    def demanda_kw(self) -> float:
        return self.md_kw + self.alumbrado_kw


@dataclass(frozen=True)
class Cuadricula:
    x0: float
    y0: float
    lado_m: int
    demanda_kw: float
    zona: str
    seds: tuple[str, ...]
    zona_calculada: str = ''  # la de su densidad, si la predominante la cambió

    @property
    def densidad_mw_km2(self) -> float:
        return (self.demanda_kw / 1000.0) / ((self.lado_m / 1000.0) ** 2)

    def contiene(self, x: float, y: float) -> bool:
        return self.x0 <= x < self.x0 + self.lado_m and self.y0 <= y < self.y0 + self.lado_m


@dataclass
class Zonificacion:
    mapa: Mapa
    cuadriculas: list[Cuadricula]
    citas: dict[str, str] = field(default_factory=dict)  # clave de la regla → «acto, artículo»

    def zona_en(self, x: float, y: float) -> str:
        for c in self.cuadriculas:
            if c.contiene(x, y):
                return c.zona
        return ZONA_FUERA

    def resumen(self) -> dict[str, int]:
        return dict(Counter(c.zona for c in self.cuadriculas))


def _valor(registro: RegistroNormativo, clave: str, fecha: str | None, citas: dict[str, str]):
    v = registro.regla(clave, fecha)
    citas[clave] = f'{v.norma.acto}, {v.regla.articulo_o_anexo}'
    return v.regla.valor


def zona_de_densidad(densidad_mw_km2: float, zonas: Iterable[Mapping]) -> str:
    """La zona de la Tabla N° 1 (art. 22.1): «desde» incluido, «hasta» excluido."""
    for z in zonas:
        desde, hasta = z['desde_mw_km2'], z['hasta_mw_km2']
        if (desde is None or densidad_mw_km2 >= desde) and (hasta is None or densidad_mw_km2 < hasta):
            return z['zona']
    raise VnrGuiaError(f'densidad {densidad_mw_km2} MW/km2 fuera de la Tabla N° 1 registrada')


def demanda_de_alumbrado(energia_kwh_anual: float, registro: RegistroNormativo, fecha: str | None = None) -> float:
    """kW del AP asignado a una SED: energía anual / (8760 × FC) × factor de coincidencia (art. 22.3)."""
    citas: dict[str, str] = {}
    fc = float(_valor(registro, REGLA_FC_AP, fecha, citas))
    fco = float(_valor(registro, REGLA_FCOINC_AP, fecha, citas))
    if energia_kwh_anual < 0:
        raise VnrGuiaError(f'energía de alumbrado negativa: {energia_kwh_anual} kWh')
    return energia_kwh_anual / (HORAS_ANIO * fc) * fco


def _origen(v: float, lado: int) -> float:
    return math.floor(v / lado) * lado


def zonificar(seds: Iterable[SedZonificable], registro: RegistroNormativo, *, mapa: Mapa = 'MT',
              fecha: str | None = None) -> Zonificacion:
    """Mapa de densidad de carga del art. 22 (ver el docstring del módulo)."""
    citas: dict[str, str] = {}
    zonas = _valor(registro, REGLA_ZONAS, fecha, citas)
    lados = [int(x) for x in _valor(registro, REGLA_LADOS, fecha, citas)]
    if lados != sorted(lados, reverse=True) or any(lados[i] % lados[i + 1] for i in range(len(lados) - 1)):
        raise VnrGuiaError(f'lados de cuadrícula {lados}: cada uno debe dividir al anterior')
    muy_alta = next(z['zona'] for z in zonas if z['hasta_mw_km2'] is None)
    lista = [s for s in seds if mapa == 'MT' or not s.industrial]
    for s in lista:
        if s.md_kw < 0 or s.alumbrado_kw < 0:
            raise VnrGuiaError(f'SED {s.codigo}: demanda negativa')

    fijas: list[Cuadricula] = []
    pendientes = {(_origen(s.x, lados[0]), _origen(s.y, lados[0])): None for s in lista}
    for nivel, lado in enumerate(lados):
        ultimo = nivel == len(lados) - 1
        grupos: dict[tuple[float, float], list[SedZonificable]] = {}
        for s in lista:
            clave = (_origen(s.x, lado), _origen(s.y, lado))
            padre = (_origen(s.x, lados[nivel - 1]), _origen(s.y, lados[nivel - 1])) if nivel else clave
            if padre in pendientes:
                grupos.setdefault(clave, []).append(s)
        siguientes = {}
        for (x0, y0), del_grupo in sorted(grupos.items()):
            demanda = sum(s.demanda_kw for s in del_grupo)
            if demanda <= 0:
                continue  # art. 22.6.4: densidad cero, eliminada
            densidad = (demanda / 1000.0) / ((lado / 1000.0) ** 2)
            zona = zona_de_densidad(densidad, zonas)
            if zona == muy_alta or ultimo:
                fijas.append(Cuadricula(x0, y0, lado, demanda, zona, tuple(sorted(s.codigo for s in del_grupo))))
            else:
                siguientes[(x0, y0)] = None
        pendientes = siguientes
    return Zonificacion(mapa, _predominante(fijas, lados[-1]), citas)


def _predominante(cuadriculas: list[Cuadricula], lado: int) -> list[Cuadricula]:
    """Art. 22.6.3: la cuadrícula del último nivel cuya zona difiere de todas las que la rodean adopta la predominante de
    ellas. Las vecinas son las de cualquier tamaño que tocan sus ocho lados y esquinas; con empate, conserva la suya."""
    salida = []
    for c in cuadriculas:
        if c.lado_m != lado:
            salida.append(c)
            continue
        vecinas = [o for o in cuadriculas if o is not c and _tocan(c, o)]
        zonas = Counter(o.zona for o in vecinas)
        if not zonas or c.zona in zonas:
            salida.append(c)
            continue
        (primera, n1), *resto = zonas.most_common()
        if resto and resto[0][1] == n1:
            salida.append(c)  # sin predominante
            continue
        salida.append(Cuadricula(c.x0, c.y0, c.lado_m, c.demanda_kw, primera, c.seds, zona_calculada=c.zona))
    return salida


def _tocan(a: Cuadricula, b: Cuadricula) -> bool:
    return (a.x0 <= b.x0 + b.lado_m and b.x0 <= a.x0 + a.lado_m and a.y0 <= b.y0 + b.lado_m
            and b.y0 <= a.y0 + a.lado_m)


# ============================================================== adaptación (arts. 23 a 44 y Anexo 6) — 108:RF-22

SECTORES = ('urbano_alta', 'urbano_media_baja', 'urbano_rural', 'rural_ser')
ANEXO6_DEFECTO = Path(__file__).resolve().parents[4] / 'config' / 'vnr' / 'anexo6_equivalencias.json'


def cargar_anexo6(ruta: Path | str | None = None) -> dict:
    return json.loads(Path(ruta or ANEXO6_DEFECTO).read_text(encoding='utf-8'))


def _n(material: str) -> str:
    return ' '.join(material.split()).casefold()


@dataclass(frozen=True)
class Equivalencia:
    material: str
    seccion_mm2: float
    tabla: int
    #: 108:RF-27: la sección de la fila usada, si la del tramo no tiene fila propia en el Anexo 6.
    seccion_de_la_fila: float | None = None


def _seccion_normalizada(anexo6: Mapping, origen: str, seccion_mm2: float, destino: str, nivel: str) -> float | None:
    """108:RF-27: la sección del Anexo 6 que sustituye a una que no tiene fila (prueba con otras empresas, 2026-12-05:
    un N2XSY de 185 mm2, entre las filas de 150 y 240, cortaba el estudio VNR entero). La inmediata superior del mismo
    material, que no rebaja su capacidad; la mayor si ninguna la supera. ``None`` si el material no está en la tabla."""
    secciones = sorted({f['seccion_mm2'] for t in anexo6['tablas']
                        if t.get('tipo') == 'tecnologia' and t.get('nivel') == nivel
                        and _n(destino) in [_n(c) for c in t['columnas']]
                        for f in t['filas'] if _n(f['origen']) == _n(origen)})
    if not secciones or seccion_mm2 in secciones:
        return None
    return next((s for s in secciones if s > seccion_mm2), secciones[-1])


def equivalencia(anexo6: Mapping, origen: str, seccion_mm2: float, destino: str, nivel: str = 'MT') -> Equivalencia:
    """Cambio de tecnología (Anexo 6, tablas de tipo «tecnologia»): ``origen`` de ``seccion_mm2`` a ``destino``. Si la
    celda trae otro material, la equivalencia lo conserva (p. ej. «CU Desnudo 185»). Una sección sin fila usa la de
    :func:`_seccion_normalizada` y lo dice en ``seccion_de_la_fila`` (108:RF-27)."""
    if _n(origen) == _n(destino):
        return Equivalencia(destino, seccion_mm2, 0)
    sustituta = _seccion_normalizada(anexo6, origen, seccion_mm2, destino, nivel)
    if sustituta is not None:
        e = equivalencia(anexo6, origen, sustituta, destino, nivel)
        return Equivalencia(e.material, e.seccion_mm2, e.tabla, sustituta)
    for t in anexo6['tablas']:
        if t.get('tipo') != 'tecnologia' or t.get('nivel') != nivel:  # MT (tablas 4-6) y BT (7-9) no se mezclan
            continue
        cols = [_n(c) for c in t['columnas']]
        if _n(destino) not in cols:
            continue
        for f in t['filas']:
            if _n(f['origen']) == _n(origen) and f['seccion_mm2'] == seccion_mm2:
                v = f['valores'][cols.index(_n(destino))]
                if v is None:
                    break
                if isinstance(v, dict):
                    return Equivalencia(v['material'], v['seccion_mm2'], t['tabla'])
                return Equivalencia(t['columnas'][cols.index(_n(destino))], v, t['tabla'])
    raise VnrGuiaError(f'Anexo 6 ({nivel}) sin equivalencia de {origen} {seccion_mm2:g} mm2 en {destino}')


def equivalencia_de_tension(anexo6: Mapping, origen: str, seccion_mm2: float, kv: float) -> Equivalencia:
    """Adaptación de 2,3 kV y 5,8 kV a 10 kV (Anexo 6, tablas 1 a 3, potencia constante)."""
    col = {2.3: 0, 5.8: 1}.get(round(kv, 1))
    if col is None:
        return Equivalencia(origen, seccion_mm2, 0)
    for t in anexo6['tablas']:
        if t.get('tipo') == 'tension':
            for f in t['filas']:
                if _n(f['origen']) == _n(origen) and f['seccion_mm2'] == seccion_mm2:
                    return Equivalencia(origen, f['valores'][col], t['tabla'])
    raise VnrGuiaError(f'Anexo 6 sin equivalencia de tensión de {origen} {seccion_mm2:g} mm2 a {kv:g} kV')


def es_corrosivo(distancia_costa_km: float | None, registro: RegistroNormativo, anexo6: Mapping, *,
                 departamento: str = '', provincia: str = '', fecha: str | None = None) -> bool:
    """Ambiente corrosivo (art. 22.1 y Anexo 6, numeral 4): franja de 7 km de la costa, salvo las provincias de la
    Tabla N° 14, que tienen sus propios tramos (o ninguno)."""
    if distancia_costa_km is None:
        return False
    for t in anexo6['tablas']:
        if t.get('tipo') == 'corrosivo_excepciones':
            for f in t['filas']:
                if _n(f['departamento']) == _n(departamento) and _n(f['provincia']) == _n(provincia):
                    return any(a <= distancia_costa_km <= b for a, b in f['tramos_corrosivos_km'])
    ancho = float(registro.regla('vnr.corrosivo.ancho_km', fecha).regla.valor)
    return 0 <= distancia_costa_km <= ancho


def porciones_por_zona(puntos: list[tuple[float, float]], zonas: Zonificacion, paso_m: float = 5.0) -> dict[str, float]:
    """Longitud (m) de una polilínea en cada zona (arts. 23.2 y 26.1): cada segmento se parte en pasos de ``paso_m`` y
    cada paso cuenta en la zona de su punto medio; fuera de toda cuadrícula, Baja."""
    salida: dict[str, float] = {}
    for (x1, y1), (x2, y2) in pairwise(puntos):
        largo = math.hypot(x2 - x1, y2 - y1)
        n = max(1, math.ceil(largo / paso_m))
        for k in range(n):
            f = (k + 0.5) / n
            z = zonas.zona_en(x1 + (x2 - x1) * f, y1 + (y2 - y1) * f)
            salida[z] = salida.get(z, 0.0) + largo / n
    return salida


@dataclass(frozen=True)
class Tramo:
    """Una porción de tramo ya situada en su zona y su ambiente."""

    codigo: str
    material: str
    seccion_mm2: float
    longitud_m: float
    subterranea: bool
    zona: str
    corrosivo: bool
    kv: float | None = None
    fases: int = 3
    sed: str = ''           # BT: la SED a la que pertenece (art. 26.3, reparto por SED)
    sed_adaptada: str = ''  # BT: el tipo de su SED ya adaptada (art. 26.1.3)
    especial: str = ''      # 'historica' (art. 43) o 'calle_angosta' (art. 44)


@dataclass(frozen=True)
class TramoAdaptado:
    existente: Tramo
    material: str
    seccion_mm2: float
    subterranea: bool
    regla: str
    subcomponente: str = ''

    @property
    def longitud_m(self) -> float:
        return self.existente.longitud_m


def _criterio(registro: RegistroNormativo, sector: str, rubro: str, fecha: str | None) -> tuple[dict, str]:
    if sector not in SECTORES:
        raise VnrGuiaError(f'sector típico «{sector}» desconocido; válidos: {", ".join(SECTORES)}')
    v = registro.regla(f'vnr.adaptacion.{sector}.{rubro}', fecha)
    return v.regla.valor, f'{v.norma.acto}, {v.regla.articulo_o_anexo}'


def _a(anexo6, t: Tramo, destino: str, cita: str, subterranea: bool, subcomponente: str = '', nivel: str = 'MT'
       ) -> TramoAdaptado:
    seccion = equivalencia_de_tension(anexo6, t.material, t.seccion_mm2, t.kv).seccion_mm2 if t.kv else t.seccion_mm2
    e = equivalencia(anexo6, t.material, seccion, destino, nivel)
    if e.seccion_de_la_fila is not None:
        cita = (f'{cita}; {t.material} {seccion:g} mm2 sin fila en el Anexo 6: se usa la de '
                f'{e.seccion_de_la_fila:g} mm2 (108:RF-27)')
    return TramoAdaptado(t, e.material, e.seccion_mm2, subterranea, cita, subcomponente)


def _aBT(anexo6, t: Tramo, destino: str, cita: str, subterranea: bool, subcomponente: str = '') -> TramoAdaptado:
    return _a(anexo6, t, destino, cita, subterranea, subcomponente, nivel='BT')


def _especial(registro: RegistroNormativo, especial: str, fecha: str | None) -> str:
    e = registro.regla('vnr.adaptacion.zonas_historicas' if especial == 'historica'
                       else 'vnr.adaptacion.calles_angostas', fecha)
    return f'{e.norma.acto}, {e.regla.articulo_o_anexo}'


def adaptar_tramo_mt(t: Tramo, sector: str, registro: RegistroNormativo, anexo6: Mapping, *,
                     fecha: str | None = None) -> TramoAdaptado:
    """Un tramo de MT con los criterios de su sector (arts. 23, 28, 33 y 38) y de las zonas especiales (arts. 43 y 44).
    El tope del 14 % del art. 28.7 es del sistema eléctrico: lo aplica :func:`adaptar_red_mt`."""
    c, cita = _criterio(registro, sector, 'mt', fecha)
    desnudo = (c.get('aerea', {}).get('otras') or c.get('aerea', {}).get('todas') or
               c.get('aerea_y_subterranea') or {}).get('desnudo_por_ambiente', {})
    por_ambiente = desnudo.get('corrosivo' if t.corrosivo else 'no_corrosivo')
    if t.especial in ('historica', 'calle_angosta') and t.subterranea:
        return _a(anexo6, t, 'NA2XSY', _especial(registro, t.especial, fecha), True)
    if 'aerea_y_subterranea' in c:
        return _a(anexo6, t, por_ambiente, cita, False)
    autoportante = 'autoportante' in _n(t.material)
    de_cobre = _n(t.material).startswith('cu')
    if sector == 'urbano_alta':
        if t.subterranea:
            na = _a(anexo6, t, 'NA2XSY', cita, True)
            if t.zona in c['subterranea']['NA2XSY_en'] or \
                    na.seccion_mm2 >= c['subterranea']['media_baja']['NA2XSY_desde_mm2']:
                return na
            return _a(anexo6, t, por_ambiente, cita, False)
        if t.zona == 'Muy Alta':
            return _a(anexo6, t, 'NA2XSY', cita, False)
        if autoportante:
            auto = c['aerea']['otras']['autoportante']
            if t.zona in auto['zonas'] and de_cobre:
                try:
                    return _a(anexo6, t, auto['CU Autoportante'], cita, False)
                except VnrGuiaError:  # «siempre y cuando exista la equivalencia respectiva» (art. 23.6)
                    pass
            return TramoAdaptado(t, t.material, t.seccion_mm2, False, cita)
        return _a(anexo6, t, por_ambiente, cita, False)
    # urbano_media_baja (art. 28)
    if t.subterranea:
        return _a(anexo6, t, c['subterranea']['tipo'], cita, True)
    if autoportante:
        if de_cobre:
            return _a(anexo6, t, c['aerea']['todas']['autoportante']['CU Autoportante'], cita, False)
        return TramoAdaptado(t, t.material, t.seccion_mm2, False, cita)
    return _a(anexo6, t, por_ambiente, cita, False)


def _tope(lista: list[Tramo], salida: list[TramoAdaptado], tope_pct: float, orden, destino, cita: str) -> None:
    total = sum(t.longitud_m for t in lista)
    subt = sum(a.longitud_m for a in salida if a.subterranea)
    for i in sorted((i for i, a in enumerate(salida) if a.subterranea and not lista[i].especial), key=orden):
        if total <= 0 or subt / total <= tope_pct / 100.0:
            break
        salida[i] = destino(lista[i], cita)
        subt -= lista[i].longitud_m


def adaptar_red_mt(tramos: Iterable[Tramo], sector: str, registro: RegistroNormativo, anexo6: Mapping, *,
                   fecha: str | None = None) -> list[TramoAdaptado]:
    """Los tramos de MT de un sistema eléctrico; en el urbano de media y baja densidad, si la red subterránea supera el
    14 % de la longitud total, los cables pasan a desnudo empezando por las secciones más delgadas (art. 28.7)."""
    lista = list(tramos)
    salida = [adaptar_tramo_mt(t, sector, registro, anexo6, fecha=fecha) for t in lista]
    if sector == 'urbano_media_baja':
        c, cita = _criterio(registro, sector, 'mt', fecha)
        desn = c['aerea']['todas']['desnudo_por_ambiente']
        _tope(lista, salida, c['subterranea']['tope_porcentaje_sistema'],
              lambda i: (lista[i].seccion_mm2, lista[i].codigo),
              lambda t, ci: _a(anexo6, t, desn['corrosivo' if t.corrosivo else 'no_corrosivo'], ci, False),
              cita + ' (28.7)')
    return salida


def adaptar_red_bt(tramos: Iterable[Tramo], sector: str, registro: RegistroNormativo, anexo6: Mapping, *,
                   fecha: str | None = None) -> list[TramoAdaptado]:
    """La red de BT de un sistema eléctrico (arts. 26, 31, 36, 41 y 43)."""
    lista = list(tramos)
    c, cita = _criterio(registro, sector, 'bt', fecha)
    salida: list[TramoAdaptado] = []
    for t in lista:
        if t.especial == 'historica' and t.subterranea:
            salida.append(_aBT(anexo6, t, 'NA2XY', _especial(registro, 'historica', fecha), True))
        elif 'aerea_y_subterranea' in c:
            salida.append(_aBT(anexo6, t, c['aerea_y_subterranea'], cita, False))
        elif sector == 'urbano_alta':
            if t.zona == 'Muy Alta':
                salida.append(_aBT(anexo6, t, c['Muy Alta'], cita, t.subterranea))
            elif not t.subterranea:
                salida.append(_aBT(anexo6, t, c['aerea_otras'], cita, False))
            elif t.sed_adaptada.split()[:1] in (['Monoposte'], ['Biposte']):
                salida.append(_aBT(anexo6, t, c['subterranea_otras']['sed_aerea'], cita, False))
            else:
                salida.append(_aBT(anexo6, t, c['subterranea_otras']['sed_no_aerea'], cita, True))
        else:  # urbano_media_baja (art. 31)
            salida.append(_aBT(anexo6, t, c['subterranea']['tipo'] if t.subterranea else c['aerea'], cita,
                             t.subterranea))
    orden = lambda i: (lista[i].fases != 2, lista[i].seccion_mm2, lista[i].codigo)  # bifásicas primero
    if sector == 'urbano_media_baja':
        _tope(lista, salida, c['subterranea']['tope_porcentaje_sistema'], orden,
              lambda t, ci: _aBT(anexo6, t, c['subterranea']['exceso'], ci, False), cita + ' (31.3)')
    if sector == 'urbano_alta':
        reparto = c['subterranea_otras']['reparto_aereo']
        pasadas = [i for i, a in enumerate(salida) if lista[i].subterranea and not a.subterranea]
        por_sed: dict[str, list[int]] = {}
        for i in pasadas:
            por_sed.setdefault(lista[i].sed, []).append(i)
        for indices in por_sed.values():  # art. 26.3: 71 % a A.1.1 y 29 % a A.1.3, por SED
            meta, acum = sum(lista[i].longitud_m for i in indices) * reparto['A.1.3'] / 100.0, 0.0
            for i in sorted(indices, key=orden):
                sub = 'A.1.3' if acum < meta else 'A.1.1'
                if sub == 'A.1.3':
                    acum += lista[i].longitud_m
                a = salida[i]
                salida[i] = TramoAdaptado(a.existente, a.material, a.seccion_mm2, False, a.regla + ' (26.3)', sub)
    return salida


def kva_adaptado(md_kw: float, sector: str, registro: RegistroNormativo, *, fecha: str | None = None) -> float:
    """kVA adaptado = máxima demanda (kW) / (f.p. × f.u.) (arts. 25.1, 30.1, 35.1 y 40.1)."""
    c, _ = _criterio(registro, sector, 'sed', fecha)
    return md_kw / (c['fp'] * c['fu'])


def adaptar_sed(tipo_existente: str, kva: float, fases: int, zona: str, sector: str, registro: RegistroNormativo, *,
                instalada_subterranea: bool = False, especial: str = '', fecha: str | None = None) -> tuple[str, str]:
    """(tipo de SED adaptada, cita) por la tabla de su sector y su zona (arts. 25, 30, 35, 40, 43 y 44)."""
    c, cita = _criterio(registro, sector, 'sed', fecha)
    if especial and instalada_subterranea:
        e = registro.regla('vnr.adaptacion.zonas_historicas' if especial == 'historica'
                           else 'vnr.adaptacion.calles_angostas', fecha)
        if any(_n(s) in _n(tipo_existente) for s in e.regla.valor['sed_subterraneas']):
            return f'{tipo_existente} {fases}ø', f'{e.norma.acto}, {e.regla.articulo_o_anexo}'
    tabla = c['tabla'].get(zona) or c['tabla'].get('otras') or c['tabla'].get('todas')
    for f in tabla:
        if f['fases'] != fases:
            continue
        if 'mayor_que' in f and not kva > f['mayor_que']:
            continue
        if 'hasta' in f and not kva <= f['hasta']:
            continue
        if 'existentes' in f and not any(_n(e) in _n(tipo_existente) for e in f['existentes']):
            continue
        return f['adaptada'], cita
    raise VnrGuiaError(f'SED {tipo_existente} {fases}ø de {kva:.1f} kVA sin fila en la tabla de {sector}/{zona}')


def adaptar_equipo(equipo: str, red_subterranea: bool, sector: str, registro: RegistroNormativo, *,
                   fecha: str | None = None) -> tuple[str, str]:
    """(equipo adaptado, cita) de protección y seccionamiento (arts. 24, 29, 34 y 39)."""
    c, cita = _criterio(registro, sector, 'proteccion', fecha)
    if any(_n(e) == _n(equipo) for e in c.get('se_mantienen', [])):
        return equipo, cita
    for existente, adaptado in (c.get('subterranea' if red_subterranea else 'aerea') or {}).items():
        if _n(existente) == _n(equipo):
            return (adaptado or equipo), cita
    raise VnrGuiaError(f'{equipo}: la Guía no lo reconoce en la red {"subterránea" if red_subterranea else "aérea"} '
                       f'del sector {sector} ({cita})')


def adaptar_luminaria(tecnologia: str, potencia_w: float, sector: str, registro: RegistroNormativo, anexo6: Mapping, *,
                      fecha: str | None = None) -> tuple[str, float, str]:
    """(tecnología adaptada, potencia en W, cita) del alumbrado (arts. 27, 32, 37, 42 y Anexo 6, tablas 10 a 13); en
    los sectores urbano-rural y rural, con su potencia máxima de sodio y de LED."""
    c, cita = _criterio(registro, sector, 'ap', fecha)
    tabla = next(t for t in anexo6['tablas'] if t['tabla'] == c['tabla_anexo6'])
    fila = next((f for f in tabla['filas'] if _n(f['origen']) == _n(tecnologia)), None)
    if fila is None:
        raise VnrGuiaError(f'luminaria {tecnologia}: sin fila en la tabla {c["tabla_anexo6"]} del Anexo 6')
    adaptada = fila['valores'][0]
    tope = c.get('sodio_max_w') if adaptada == 'Sodio' else c.get('led_max_w')
    return adaptada, (min(potencia_w, tope) if tope else potencia_w), cita


# ============================================================== códigos VNR y cálculo (art. 17.2, Anexos 2 y 3) — 108:RF-23

SIN_CODIGO = 'SIN CÓDIGO: '
ANEXO2_DEFECTO = Path(__file__).resolve().parents[4] / 'config' / 'vnr' / 'anexo2_codigos.json'

#: Cómo nombra el Anexo 2 cada material, por nivel y por tipo de red: (subcomponente, raíz de la descripción).
_RAICES = {
    ('MT', False): ('A1 ', {'aa desnudo': 'CONDUCTOR DE AA O SIMIL.', 'cu desnudo': 'CONDUCTOR DE COBRE',
                            'cu protegido': 'CONDUCTOR DE COBRE PROTEGIDO', 'aa protegido': 'CONDUCTOR DE AA PROTEGIDO',
                            'al autoportante': 'AUTOPORTANTE DE AL', 'cu autoportante': 'AUTOPORTANTE DE CU'}),
    ('MT', True): ('B1 ', {'na2xsy': 'CABLE NA2XSY', 'n2xsy': 'CABLE N2XSY', 'nky': 'CABLE NKY',
                           'n2ysey': 'CABLE N2YSEY', 'nysy': 'CABLE NYSY', 'n2ysy': 'CABLE N2YSY'}),
    ('BT', False): ('A1.1', {'al autoportante': 'SP AUTOPORTANTE DE AL', 'cu autoportante': 'SP AUTOPORTANTE DE CU',
                             'al desnudo': 'SP COND. DESNUDO DE AL', 'cu desnudo': 'SP COND. DESNUDO DE CU',
                             'al protegido': 'SP COND. CUBIERTO DE AL', 'cu protegido': 'SP COND. DE CU CUBIERTO'}),
    ('BT', True): ('B1.1', {'na2xy': 'SP CABLE NA2XY', 'nyy - unipolar o tripolar': 'SP CABLE NYY',
                            'nky': 'SP CABLE NKY', 'n2xy': 'SP CABLE N2XY'}),
}
_CALIFICATIVOS = ('PROTEGIDO', 'CUBIERTO', 'DOBLE TERNA', 'SP+AP', 'NEUTRO')
_SED_PREFIJO = {'monoposte': ('A1 ', 'MONOPOSTE'), 'biposte': ('A2 ', 'BIPOSTE'),
                'convencional': ('A3 ', 'S.E. CONVENCIONAL '), 'compacta pedestal': ('A4 ', 'COMPACTA PEDESTAL'),
                'compacta bóveda': ('A5 ', 'COMPACTA BOVEDA')}


def cargar_anexo2(ruta: Path | str | None = None) -> dict:
    return json.loads(Path(ruta or ANEXO2_DEFECTO).read_text(encoding='utf-8'))


def _sec(seccion_mm2: float) -> str:
    return f'{seccion_mm2:g}'.replace('.', ',')


def codigo_de_red(anexo2: Mapping, nivel: str, subterranea: bool, material: str, seccion_mm2: float,
                  conductores: int = 3, subcomponente: str = '') -> str:
    """El código VNR (Anexo 2) de un tramo: subcomponente, raíz de su material y «Nx<sección> mm2» (o «N-1x»)."""
    codigos, sub = _codigos_de_red(anexo2, nivel, subterranea, material, seccion_mm2, conductores, subcomponente)
    if len(codigos) != 1:
        raise VnrGuiaError(f'{material} {conductores}x{_sec(seccion_mm2)} mm2 en {sub}: '
                           + ('sin código en el Anexo 2' if not codigos else f'varios códigos {codigos}'))
    return codigos[0]


def _familia_de_red(anexo2: Mapping, nivel: str, subterranea: bool, material: str, conductores: int,
                    subcomponente: str = '') -> tuple[list[dict], str, str]:
    """(códigos del Anexo 2 de la familia, subcomponente, raíz): el material en su subcomponente, sin calificativos."""
    sub, raices = _RAICES[(nivel, subterranea)]
    raiz = raices.get(_n(material))
    if raiz is None:
        raise VnrGuiaError(f'{material} ({nivel}, {"subterránea" if subterranea else "aérea"}): sin raíz en el Anexo 2')
    sub = subcomponente or sub
    familia = [c for c in anexo2['codigos'] if c['subcomponente'].startswith(sub) and raiz in c['descripcion']
               and not any(q in c['descripcion'] and q not in raiz for q in _CALIFICATIVOS)]
    return familia, sub, raiz


def _forma(conductores: int, seccion: str) -> re.Pattern:
    return re.compile(rf'(?<![\d,])(?:{conductores}x|{conductores}-1x){seccion} mm2')


def _codigos_de_red(anexo2: Mapping, nivel: str, subterranea: bool, material: str, seccion_mm2: float,
                    conductores: int = 3, subcomponente: str = '') -> tuple[list[str], str]:
    familia, sub, _raiz = _familia_de_red(anexo2, nivel, subterranea, material, conductores, subcomponente)
    forma = _forma(conductores, re.escape(_sec(seccion_mm2)))
    return sorted({c['codigo'] for c in familia if forma.search(c['descripcion'])}), sub


#: 108:RF-156: en los códigos VNR de red del Anexo 2, la sección va en tres cifras tras las dos letras del material
#: («ND03513» es «SP CABLE NA2XY 3-1x35 mm2», «NA05003» es «CABLE NA2XSY 3x50 mm2»).
_SECCION_EN_EL_CODIGO = slice(2, 5)


def codigos_de_la_familia(anexo2: Mapping, nivel: str, subterranea: bool, material: str, seccion_mm2: float,
                          conductores: int = 3, subcomponente: str = '') -> tuple[tuple[str, str], ...]:
    """108:RF-156: los códigos que la familia del Anexo 2 daría al material con su sección cuando el Anexo 2 no la
    trae: el de cada hermano (mismo subcomponente, raíz y conductores) con su sección cambiada, solo si el hermano
    lleva su propia sección en el lugar de la sección del código. Devuelve (código deducido, hermano). Solo valen los
    que el SICODI de la fijación tenga (art. 9.4: los códigos los crea Osinergmin; art. 12.1: se valoriza con los de la
    última fijación); el filtro lo hace el cálculo, que tiene la tabla."""
    if float(seccion_mm2) != int(seccion_mm2) or not 0 < int(seccion_mm2) < 1000:
        return ()
    try:
        familia, _sub, _raiz = _familia_de_red(anexo2, nivel, subterranea, material, conductores, subcomponente)
    except VnrGuiaError:
        return ()
    propia = f'{int(seccion_mm2):03d}'
    salida: dict[str, str] = {}
    del_anexo = {c['codigo'] for c in anexo2['codigos']}   # un código del Anexo 2 ya describe otra cosa: no se toma
    for c in familia:
        m = re.search(rf'(?<![\d,])(?:{conductores}x|{conductores}-1x)(\d+) mm2', c['descripcion'])
        if not m or c['codigo'][_SECCION_EN_EL_CODIGO] != f'{int(m.group(1)):03d}':
            continue
        deducido = c['codigo'][:2] + propia + c['codigo'][5:]
        if deducido not in del_anexo:
            salida.setdefault(deducido, c['codigo'])
    return tuple(sorted(salida.items()))


def codigo_de_sed(anexo2: Mapping, tipo_adaptado: str, kva: float) -> tuple[str, float]:
    """(código VNR, kVA de catálogo) de una SED adaptada: un solo transformador, «N kVA (3F)» si es 3ø o «1xN kVA» si es
    1ø (los bancos de monofásicos no se permiten, art. 25.6), con la menor capacidad del Anexo 2 que cubre el kVA
    adaptado (decisión de 4d, 16-11: la Guía da el kVA adaptado; la capacidad sale del catálogo de códigos)."""
    fases = 1 if tipo_adaptado.rstrip().endswith('1ø') else 3
    tipo = _n(tipo_adaptado.replace('3ø', '').replace('1ø', ''))
    sub, raiz = _SED_PREFIJO.get(tipo, (None, None))
    if sub is None:
        raise VnrGuiaError(f'SED «{tipo_adaptado}» sin subcomponente en el Anexo 2')
    forma = re.compile(r'(?<![\dx,])(\d+(?:,\d+)?) kVA \(3F\)$' if fases == 3 else r'\b1x(\d+(?:,\d+)?) kVA$')
    opciones = []
    for c in anexo2['codigos']:
        if c['grupo'].startswith('2') and c['subcomponente'].startswith(sub) and raiz in c['descripcion'] \
                and 'SUBTERRANEA' not in c['descripcion']:
            m = forma.search(c['descripcion'])
            if m:
                opciones.append((float(m.group(1).replace(',', '.')), c['codigo']))
    validas = sorted(o for o in opciones if o[0] >= kva - 1e-9)
    if not validas:
        tope = max((o[0] for o in opciones), default=0)
        raise VnrGuiaError(f'SED {tipo_adaptado} de {kva:.1f} kVA: el Anexo 2 llega a {tope:g} kVA')
    return validas[0][1], validas[0][0]


#: El tipo de un equipo de la MT en VNR-GIS es el prefijo de su código VNR del Anexo 2 (componente C); los que la Guía
#: adapta (arts. 24, 29, 34 y 39) con el nombre con que los nombra su criterio de protección.
EQUIPO_POR_PREFIJO = {'IN': 'Interruptor', 'SC': 'Seccionador bajo carga', 'SE': 'Seccionador Unipolar (x1, x2, x3)',
                      'SF': 'Seccionador fusible (cut-out)', 'RE': 'Reconectador', 'SL': 'Seccionalizador'}
#: La palabra de la descripción del Anexo 2 que distingue al equipo adaptado («Reconectador SF6» → «SF6»).
_DISTINTIVO = {'sf6': 'SF6', 'electronico': 'ELECTRONICO', 'vacio': 'VACIO'}


def codigo_de_equipo(anexo2: Mapping, prefijo: str, kv: float | None, adaptado: str = '') -> tuple[str, str]:
    """(código VNR, nota) de un equipo de protección y seccionamiento de la MT o de su componente C4 (bancos,
    reguladores, pararrayos): el del ``prefijo`` a la tensión ``kv``, con la palabra que distingue al ``adaptado`` si el
    catálogo la tiene. VNR-GIS no da la corriente nominal: se toma la menor del catálogo y la nota lo dice."""
    candidatos = [c for c in anexo2['codigos'] if c['grupo'].startswith('1') and c['componente'].startswith('C ')
                  and c['codigo'].startswith(prefijo)]
    if not candidatos:
        raise VnrGuiaError(f'equipo {prefijo}: sin código en el componente C de la MT del Anexo 2')
    if kv is not None:
        texto_kv = f'{kv:g}'.replace('.', ',') + ' kV'
        a_su_tension = [c for c in candidatos if texto_kv.lower() in c['descripcion'].lower()]
        candidatos = a_su_tension or candidatos
    palabra = next((v for k, v in _DISTINTIVO.items() if k in _n(adaptado)), '')
    con_palabra = [c for c in candidatos if palabra and palabra in _n(c['descripcion']).upper()]
    candidatos = con_palabra or candidatos

    def corriente(c):
        m = re.search(r'In\s*=\s*(\d+)', c['descripcion'])
        return (int(m.group(1)) if m else 0, c['codigo'])
    elegido = min(candidatos, key=corriente)
    return elegido['codigo'], 'corriente nominal no declarada en VNR-GIS: la menor del catálogo a su tensión'


@dataclass(frozen=True)
class ItemMetrado:
    """Una partida del metrado adaptado: código VNR, cantidad (km para las redes, unidades para el resto) y las claves
    del SICODI (tensión de la Tabla 9 y secundario de la Tabla 11 o tensión BT del Anexo 3)."""

    codigo: str
    cantidad: float
    tension: str
    secundario: str
    origen: str = ''      # qué instalación existente lo produjo
    subfamilia: str = ''  # la del subcomponente del Anexo 2: desambigua el SICODI (A1.1 y A1.3 comparten código)
    #: 108:RF-102: por qué la partida se mide pero no tiene costo propio (el Anexo 3 le da unidad de costo «-»: las
    #: estructuras 1 D1 y 3 A6.x y las subestaciones 2 B1 y 2 B2). No es un hueco: su costo va en la red por km.
    sin_costo: str = ''
    #: 108:RF-150: el ítem del Anexo 2 (A5, B5, A6.1…) cuando dos filas comparten subfamilia (el control del AP de la red
    #: aérea y el de la subterránea): sin él, la fila del formato es la primera.
    item: str = ''
    #: 108:RF-153: la partida es una conexión (acometida, punto de conexión o suministro, Anexo 2 «4 CONEXIONES»):
    #: fuera del SER se excluye del VNR del VAD por norma, medida y con su motivo.
    conexion: bool = False
    #: 108:RF-156, RF-157: los códigos posibles de una partida «SIN CÓDIGO» de red, cada uno con el código del Anexo 2
    #: que da su fila del formato: los varios del Anexo 2 (``regla`` «varios») o los que se deducen de su familia por
    #: la sección (``regla`` «familia»). El cálculo elige con el SICODI de la fijación; nunca el más parecido.
    alternativas: tuple[tuple[str, str], ...] = ()
    regla_alternativas: str = ''
    #: 108:RF-156: el código del Anexo 2 cuya fila del formato toma una partida con un código de la fijación que el
    #: Anexo 2 cargado no trae (su hermano de familia).
    fila_como: str = ''


@dataclass(frozen=True)
class LineaVnr:
    item: ItemMetrado
    costo_unitario: float | None
    subtotal: float | None
    motivo: str = ''  # por qué no hay costo: hueco nombrado, nunca cero
    #: 108:RF-151: con qué clave del SICODI se valoró cuando no es la de la partida (la letra de BT o el secundario
    #: únicos que la fijación da a su código); vacío si la clave es la misma.
    anotacion: str = ''
    #: 108:RF-153: excluida del VNR del VAD por norma (su motivo va en ``motivo``): no es hueco ni vale cero.
    excluida: bool = False
    #: 108:RF-158: el código es de la fijación (o del Anexo 2), pero el SICODI vigente no le da costo en su sector,
    #: tensión y secundario: hueco declarado, que el operador resuelve con su costo sustentado (art. 16.3).
    sin_costo_sicodi: bool = False
    #: 108:RF-159: valorizada con el costo que cargó la empresa con su sustento (art. 16.3), no con el SICODI.
    costo_empresa: bool = False


#: 108:RF-153: por qué las conexiones salen del VNR del VAD. La Guía las costea aparte (art. 16.4, num. 4: «Costos de
#: Conexión de Suministros Convencionales» y «No Convencionales», que fija el proceso de los costos de conexión) y el
#: TdR del VAD excluye de lo que reconoce el VAD la atención de nuevos suministros (conexiones) (num. 6.3). En el SER
#: el VADBT sí incluye los costos de conexión (TdR 8.4.2) y la exclusión no vale.
MOTIVO_CONEXIONES = ('excluida por norma: la conexión se costea en la fijación de los costos de conexión (Guía RCD '
                     '232-2017, art. 16.4, num. 4, a y b) y no entra en el VAD (TdR del VAD, num. 6.3)')


def es_sector_ser(sector_sicodi: str) -> bool:
    """108:RF-153: el sector típico SER del SICODI («SER», «ST SER»), donde el VADBT incluye las conexiones."""
    return str(sector_sicodi or '').replace(' ', '').upper().endswith('SER')


#: 108:RF-151: las letras de baja tensión de la Tabla N.° 9 del Anexo 3 (220 V, 380/220 V y 440/220 V).
LETRAS_BT = frozenset('XYZ')
#: 108:RF-151: los materiales de estructura de la Tabla N.° 11 del Anexo 3 (madera, hormigón, concreto, fierro y fibra
#: de vidrio). Un costo con otro secundario («E» sin estructura o red compartida, «X» ninguno, «I») no lleva estructura
#: propia: la de la partida no cambia su costo.
MATERIALES_DE_ESTRUCTURA = frozenset('ABCDF')


def costo_de_partida(tabla_costos, it: ItemMetrado, sector: str):
    """108:RF-151: el costo de una partida en el SICODI y, si su clave exacta no está, el que la fijación da a su código
    con la única letra de BT o el único secundario sin estructura que tiene en ese sector. Devuelve (costo, motivo,
    anotación); ``costo`` es ``None`` si no hay ninguno, nunca el más parecido.

    Caso real (2026-12-09, expediente de la empresa de prueba): el SICODI de la RR VAD 2023-2027 da la BT de 1 039
    códigos con la letra X sola (una fila con Y en todo el libro), y el expediente declara su BT con Y (380/220 V) y Z
    (440/220 V): 1 077 partidas quedaban sin costo. Y los equipos de la MT y el control del AP los da con secundario
    «E», «I» o «X» (sin estructura), mientras la partida lleva el material de los postes de su sector."""
    costo, motivo = tabla_costos.resolver(it.codigo, it.tension, it.secundario, sector, it.subfamilia)
    if costo is not None or not hasattr(tabla_costos, 'tensiones_de'):
        return costo, motivo, ''
    notas: list[str] = []
    tension = it.tension
    # La letra se cambia solo dentro de su nivel (Tabla 9): una partida de BT nunca toma el costo de una tensión de MT,
    # ni al revés. En la MT, el código del Anexo 2 ya fija el equipo (SE040002311 dice «22.9 kV» y el SICODI de prueba
    # lo da en ST2 solo con la letra D): la única tensión de MT que la fijación le da en el sector es su costo.
    mismo_nivel = LETRAS_BT if tension in LETRAS_BT else (tabla_costos.tensiones_de(it.codigo, sector) - LETRAS_BT)
    letras = tabla_costos.tensiones_de(it.codigo, sector) & mismo_nivel
    if tension not in letras and len(letras) == 1:
        (unica,) = letras
        nivel = 'BT' if tension in LETRAS_BT else 'MT'
        notas.append(f'{nivel} {tension} con la letra {unica}, la única de {nivel} que el SICODI da a {it.codigo} en '
                     f'{sector}')
        tension = unica
    secundario = it.secundario
    secundarios = tabla_costos.estructuras_de(it.codigo, tension, sector)
    if secundario not in secundarios and len(secundarios) == 1:
        (unico,) = secundarios
        if unico not in MATERIALES_DE_ESTRUCTURA:
            notas.append(f'secundario {unico} (sin estructura propia), el único que el SICODI da a {it.codigo}/'
                         f'{tension} en {sector}')
            secundario = unico
    if not notas:
        return costo, motivo, ''
    costo, motivo = tabla_costos.resolver(it.codigo, tension, secundario, sector, it.subfamilia)
    return (costo, motivo, '; '.join(notas)) if costo is not None else (None, motivo, '')


@dataclass(frozen=True)
class ResultadoVnr:
    sector_sicodi: str
    lineas: tuple[LineaVnr, ...]
    ine: tuple[tuple[str, float, float], ...]
    huella_costos: str
    formula: str

    @property
    def vnr_ie(self) -> float:
        return sum(x.subtotal for x in self.lineas if x.subtotal is not None)

    @property
    def vnr_ine(self) -> float:
        return sum(c * u for _, c, u in self.ine)

    @property
    def huecos(self) -> tuple[LineaVnr, ...]:
        return tuple(x for x in self.lineas if x.subtotal is None and not x.item.sin_costo and not x.excluida)

    @property
    def excluidas(self) -> tuple[LineaVnr, ...]:
        """108:RF-153: las partidas excluidas del VNR del VAD por norma, medidas y con su motivo."""
        return tuple(x for x in self.lineas if x.excluida)

    @property
    def completo(self) -> bool:
        return not self.huecos

    @property
    def total(self) -> float | None:
        """VNR = MIE × CEIE + MINE × CINE; sin total mientras quede un hueco."""
        return self.vnr_ie + self.vnr_ine if self.completo else None

    @property
    def sin_costo_sicodi(self) -> tuple[LineaVnr, ...]:
        """108:RF-158: las partidas con código que el SICODI vigente no costea en su sector, declaradas."""
        return tuple(x for x in self.huecos if x.sin_costo_sicodi)

    @property
    def total_declarado(self) -> float | None:
        """108:RF-158: el VNR con las partidas sin costo en el SICODI vigente declaradas (medidas, sin valor): existe
        cuando son los únicos huecos. Con cualquier otro hueco (sin código, sin dato) no hay total."""
        if self.huecos and all(x.sin_costo_sicodi for x in self.huecos):
            return self.vnr_ie + self.vnr_ine
        return self.total


#: 108:RF-158: lo que puede hacer el operador con una partida que el SICODI vigente no costea en su sector.
QUE_HACER_SIN_COSTO = ('cargue su costo con su sustento (órdenes de compra, contratos, facturas o estudios; Guía RCD '
                       '232-2017, art. 16.3) en «Costos de la empresa» del estudio VNR, o pida a Osinergmin el código '
                       'o su costo (art. 9.4)')


def _total(costo) -> float | None:
    return None if costo is None else costo.componentes.get('total')


def _linea_valorizada(it: ItemMetrado, tabla_costos, sector: str, anotacion_codigo: str = '') -> LineaVnr:
    """La partida con el costo de la fijación (art. 12.1, 108:RF-151); si el SICODI vigente no lo trae, con el costo
    que cargó la empresa con su sustento (art. 16.3, 108:RF-159) o declarada sin costo en el SICODI (108:RF-158)."""
    costo, motivo, anotacion = costo_de_partida(tabla_costos, it, sector)
    total = _total(costo)
    notas = '; '.join(x for x in (anotacion_codigo, anotacion) if x)
    if total is not None:
        return LineaVnr(it, total, total * it.cantidad, anotacion=notas)
    propio = costo_de_empresa(tabla_costos, it, sector)
    if propio is not None:
        valor, fuente = propio
        nota = f'costo de la empresa (Guía RCD 232-2017, art. 16.3), sustento: {fuente}'
        return LineaVnr(it, valor, valor * it.cantidad, anotacion='; '.join(x for x in (anotacion_codigo, nota) if x),
                        costo_empresa=True)
    base = motivo or f'{it.codigo}/{it.tension}/{it.secundario}/{sector}'
    return LineaVnr(it, None, None, f'sin costo estándar en el SICODI vigente para {base}'
                                    f'{"; " + anotacion_codigo if anotacion_codigo else ""}: {QUE_HACER_SIN_COSTO}',
                    anotacion=anotacion_codigo, sin_costo_sicodi=True)


def codigos_de_la_fuente(tabla_costos) -> set[str]:
    """Los códigos VNR que trae la fuente de costos (el SICODI de la fijación), en cualquier sector."""
    return {k[0] for k in getattr(tabla_costos, 'filas', {})} | {k[0] for k in getattr(tabla_costos, 'ambiguos', {})}


def _linea_por_alternativas(it: ItemMetrado, tabla_costos, sector: str) -> LineaVnr | None:
    """108:RF-156, RF-157: una partida «SIN CÓDIGO» de red que el SICODI de la fijación resuelve sin elegir el más
    parecido. ``None`` si no la resuelve: queda el hueco nombrado de siempre."""
    if not it.alternativas:
        return None
    if it.regla_alternativas == 'varios':
        # 108:RF-157: el Anexo 2 da varios códigos (NA2XY «1x10» casa con «2-1x10» y «3-1x10») y la fijación les da el
        # mismo costo en el sector: el VNR (art. 17.2, con el costo del art. 12.1) no depende de cuál sea.
        lineas = [_linea_valorizada(replace(it, codigo=c, fila_como=f, alternativas=(), regla_alternativas=''),
                                    tabla_costos, sector) for c, f in it.alternativas]
        valores = {round(x.costo_unitario, 6) for x in lineas if x.costo_unitario is not None and not x.costo_empresa}
        if len(valores) != 1 or any(x.costo_unitario is None or x.costo_empresa for x in lineas):
            return None
        elegida = lineas[0]
        codigos = ', '.join(c for c, _ in it.alternativas)
        nota = (f'{it.origen}: {codigos} tienen el mismo costo estándar en {sector} ({elegida.costo_unitario:,.2f}); '
                f'la valorización no depende de cuál aplica (Guía RCD 232-2017, arts. 12.1 y 17.2); se registra '
                f'{elegida.item.codigo}')
        return replace(elegida, anotacion='; '.join(x for x in (nota, elegida.anotacion) if x))
    if it.regla_alternativas == 'familia':
        # 108:RF-156: el código no está en el Anexo 2 cargado pero sí en el SICODI de la fijación, que lo creó (art.
        # 9.4): se deduce de su familia por la sección y se valoriza con el costo de la fijación (art. 12.1).
        de_la_fijacion = codigos_de_la_fuente(tabla_costos)
        hallados = [(c, f) for c, f in it.alternativas if c in de_la_fijacion]
        if len(hallados) != 1:
            return None
        ((codigo, hermano),) = hallados
        nota = (f'código {codigo} de la fijación (SICODI), que el Anexo 2 cargado no trae: deducido de su familia por la '
                f'sección, como {hermano} (Guía RCD 232-2017, art. 9.4) y valorizado con el costo de la última fijación '
                f'(art. 12.1)')
        return _linea_valorizada(replace(it, codigo=codigo, fila_como=hermano, alternativas=(), regla_alternativas='',
                                         origen=f'{it.origen}; {nota}'), tabla_costos, sector, nota)
    return None


# ============================================================== costos de la empresa con su sustento — 108:RF-159

def _clave_costo(d: Mapping) -> tuple[str, str, str, str]:
    return tuple(str(d.get(k) or '').strip() for k in ('codigo', 'tension', 'secundario', 'sector'))  # type: ignore


def validar_costos_de_empresa(costos: Iterable[Mapping]) -> list[dict]:
    """108:RF-159: cada costo de la empresa con su clave completa (código, tensión, secundario y sector típico del
    SICODI), un valor positivo y su sustento (art. 16.3: órdenes de compra, contratos, facturas o estudios)."""
    salida = []
    for d in costos:
        clave = _clave_costo(d)
        if not all(clave):
            raise VnrGuiaError('cada costo de la empresa lleva código, tensión, secundario y sector típico del SICODI')
        try:
            valor = float(d.get('costo'))
        except (TypeError, ValueError):
            raise VnrGuiaError(f'{"/".join(clave)}: el costo no es un número') from None
        if not valor > 0:
            raise VnrGuiaError(f'{"/".join(clave)}: el costo debe ser mayor que cero')
        fuente = str(d.get('fuente') or '').strip()
        if not fuente:
            raise VnrGuiaError(f'{"/".join(clave)}: falta el sustento del costo (orden de compra, contrato, factura o '
                               f'estudio; Guía RCD 232-2017, art. 16.3)')
        salida.append({'codigo': clave[0], 'tension': clave[1], 'secundario': clave[2], 'sector': clave[3],
                       'costo': valor, 'fuente': fuente, **({'fecha': d['fecha']} if d.get('fecha') else {})})
    return salida


class _ConCostosDeEmpresa:
    """La fuente de costos del SICODI con los costos de la empresa al lado: el SICODI manda; los de la empresa solo
    valen donde el SICODI vigente no da costo (108:RF-159)."""

    def __init__(self, tabla, costos: dict[tuple[str, str, str, str], tuple[float, str]]):
        self._tabla = tabla
        self.costos_empresa = costos

    def __getattr__(self, nombre):
        return getattr(self._tabla, nombre)


def con_costos_de_empresa(tabla_costos, costos: Iterable[Mapping]):
    """108:RF-159: la tabla de costos con los costos validados de la empresa (``validar_costos_de_empresa``)."""
    validos = validar_costos_de_empresa(costos)
    if not validos:
        return tabla_costos
    return _ConCostosDeEmpresa(tabla_costos, {_clave_costo(d): (d['costo'], d['fuente']) for d in validos})


def costo_de_empresa(tabla_costos, it: ItemMetrado, sector: str) -> tuple[float, str] | None:
    return (getattr(tabla_costos, 'costos_empresa', None) or {}).get((it.codigo, it.tension, it.secundario, sector))


def calcular_vnr(items_ie: Iterable[ItemMetrado], tabla_costos, sector_sicodi: str, registro: RegistroNormativo, *,
                 ine: Iterable[tuple[str, float, float]] = (), fecha: str | None = None,
                 exigir_partidas: bool = False) -> ResultadoVnr:
    """Art. 17.2: cada partida con el costo estándar de la última fijación (art. 12.1) que la tabla del SICODI da para su
    código, tensión, secundario y sector típico; INE como (descripción, cantidad, costo de la empresa) (art. 16.5)."""
    formula = registro.regla('vnr.formula', fecha)
    sectores = {k[3] for k in getattr(tabla_costos, 'filas', {})}
    if sectores and sector_sicodi not in sectores:
        raise VnrGuiaError(f'sector típico {sector_sicodi} no está en la tabla de costos ({", ".join(sorted(sectores))})')
    lineas = []
    for it in items_ie:
        if it.cantidad < 0:
            raise VnrGuiaError(f'{it.codigo}: cantidad negativa {it.cantidad}')
        if it.conexion and not es_sector_ser(sector_sicodi):     # 108:RF-153: fuera del VNR del VAD, medida
            lineas.append(LineaVnr(it, None, None, MOTIVO_CONEXIONES, excluida=True))
            continue
        if it.codigo.startswith(SIN_CODIGO):
            lineas.append(_linea_por_alternativas(it, tabla_costos, sector_sicodi) or LineaVnr(it, None, None, it.origen))
            continue
        if it.sin_costo:  # 108:RF-102: se mide, no se valoriza dos veces
            lineas.append(LineaVnr(it, None, None, it.sin_costo))
            continue
        lineas.append(_linea_valorizada(it, tabla_costos, sector_sicodi))
    ine = tuple(ine)
    for desc, cant, costo in ine:
        if cant < 0 or costo < 0:
            raise VnrGuiaError(f'INE {desc}: cantidad o costo negativo')
    if exigir_partidas and not lineas and not ine:
        # 09-12 (e2e F17 de la 108): con un inventario cuyos tramos no se pudo leer ninguno, el estudio salía «completo»
        # con un VNR de 0; sin ninguna partida no hay VNR que dar, y lo que falta se nombra como hueco, nunca cero.
        # Las altas y bajas (art. 18) sí valoran a propósito un conjunto vacío: un año sin bajas vale 0.
        lineas.append(LineaVnr(ItemMetrado(f'{SIN_CODIGO}sin partidas', 0.0, '', ''), None, None,
                               'ningún elemento del inventario dio una partida valorizable: el VNR no puede ser 0'))
    huella = getattr(getattr(tabla_costos, 'fuente', None), 'huella', '')
    return ResultadoVnr(sector_sicodi, tuple(lineas), tuple(ine), huella,
                        f'{formula.regla.valor} ({formula.norma.acto}, {formula.regla.articulo_o_anexo})')


def sumar_resultados(resultados: Iterable[ResultadoVnr], sector_sicodi: str = '') -> ResultadoVnr:
    """108:RF-85: el VNR de varios sistemas (un sector típico, la empresa) con las partidas de cada uno, sin volver a
    costearlas: cada una conserva el costo de su sector. Sin ningún sistema, un resultado vacío."""
    lista = list(resultados)
    lineas = tuple(x for r in lista for x in r.lineas)
    ine = tuple(x for r in lista for x in r.ine)
    huella = next((r.huella_costos for r in lista if r.huella_costos), '')
    formula = next((r.formula for r in lista if r.formula), '')
    return ResultadoVnr(sector_sicodi or ', '.join(dict.fromkeys(r.sector_sicodi for r in lista)), lineas, ine, huella,
                        formula)


# ============================================================== el sector típico de cada sistema — 108:RF-83

REGLA_SECTORES_TIPICOS = 'vad.sectores_tipicos'
#: El capítulo de la Guía por las palabras de la descripción del sector en la norma de sectores típicos. Los títulos de
#: los capítulos de la Guía son «Sector Típico Urbano de Alta Densidad», «… de Media y Baja Densidad», «… Urbano Rural»
#: y «Sectores Típicos Rural y SER»; la RD 204-2025-MINEM/DGE (art. 1) describe el 1 «urbano de alta densidad», el 2
#: «urbano de media y baja densidad», el 3 «urbano-rural», el 4 «rural» y el SER «rural … Electrificación Rural». Se
#: busca en este orden: «urbano-rural» antes que «rural».
_CAPITULO_POR_DESCRIPCION = (('alta densidad', 'urbano_alta'), ('media y baja', 'urbano_media_baja'),
                             ('urbano-rural', 'urbano_rural'), ('urbano rural', 'urbano_rural'),
                             ('rural', 'rural_ser'))


def _codigo_sector(texto: str) -> str:
    """«ST2», «st 2» y «2» son el mismo sector: el SICODI y el expediente de una misma empresa no lo escriben igual."""
    t = str(texto or '').strip().upper()
    m = re.fullmatch(r'S(?:T|D)?\s*(\d+)', t)
    return m.group(1) if m else t


def sector_de_la_guia(sector_tipico: str, registro: RegistroNormativo, fecha: str | None = None) -> tuple[str, str]:
    """108:RF-83: (sector de la Guía, cita) del código de sector típico que declara el expediente, por la norma de
    sectores típicos vigente en ``fecha`` (``vad.sectores_tipicos``). Sin norma vigente o con un código que ella no
    trae, error: el capítulo de la Guía no se supone."""
    from ...dominio.registro_normativo import RegistroError
    try:
        v = registro.regla(REGLA_SECTORES_TIPICOS, fecha)
    except RegistroError as exc:
        raise VnrGuiaError(f'sector típico {sector_tipico}: sin la norma de sectores típicos vigente al '
                           f'{fecha or "día de hoy"} ({exc})') from exc
    codigo = _codigo_sector(sector_tipico)
    for s in v.regla.valor or ():
        if _codigo_sector(s.get('sector')) != codigo:
            continue
        desc = _n(str(s.get('descripcion') or ''))
        for palabras, sector in _CAPITULO_POR_DESCRIPCION:
            if palabras in desc:
                return sector, f'{v.norma.acto}, {v.regla.articulo_o_anexo}: «{s.get("descripcion")}»'
        break
    raise VnrGuiaError(f'sector típico {sector_tipico}: la norma de sectores típicos vigente ({v.norma.acto}) no lo '
                       'trae con una descripción que diga su capítulo de la Guía')


def sector_en_tabla(sector_tipico: str, tabla_costos) -> str | None:
    """108:RF-83: el sector del SICODI que corresponde al declarado (el mismo o el mismo número); ``None`` si no está.
    Una tabla sin filas por sector (las pruebas) acepta el declarado tal cual."""
    sectores = {k[3] for k in getattr(tabla_costos, 'filas', {})}
    if not sectores or sector_tipico in sectores:
        return sector_tipico
    codigo = _codigo_sector(sector_tipico)
    return next((s for s in sorted(sectores) if _codigo_sector(s) == codigo), None)


def items_de_red(adaptados: Iterable[TramoAdaptado], anexo2: Mapping, nivel: str, tension: str, *,
                 postes: str = 'C', conductores: int = 3,
                 por_tramo: dict[str, ItemMetrado] | None = None) -> list[ItemMetrado]:
    """Partidas de una red adaptada: km por código. ``postes`` es el código de estructura de la Tabla 11 del sector
    (C concreto, A madera) y la red subterránea va con X. La subfamilia de cada partida es la del subcomponente del
    Anexo 2 donde está su código: en el SICODI, la BT sobre estructura del SP (A.1.3) se distingue por ella."""
    salida: dict[tuple, float] = {}
    for a in adaptados:
        sub = a.subcomponente.replace('A.1.', 'A1.') if a.subcomponente else ''
        sec = 'X' if a.subterranea else postes
        subfam = ''
        alternativas: tuple[tuple[str, str], ...] = ()
        regla = ''
        n = a.existente.fases if nivel == 'BT' else conductores
        try:
            cod, origen = codigo_de_red(anexo2, nivel, a.subterranea, a.material, a.seccion_mm2, n, sub),                 f'{nivel} adaptada'
            sub_real = sub or _RAICES[(nivel, a.subterranea)][0]
            subfam = next(c['subcomponente'] for c in anexo2['codigos']
                          if c['codigo'] == cod and c['subcomponente'].startswith(sub_real)).split(' ', 1)[1]
        except VnrGuiaError as exc:  # el Anexo 2 no tiene ese código: la partida queda como hueco nombrado
            cod, origen = f'{SIN_CODIGO}{a.material} {_sec(a.seccion_mm2)} mm2', str(exc)
            if (nivel, a.subterranea) in _RAICES and _n(a.material) in _RAICES[(nivel, a.subterranea)][1]:
                # 108:RF-156, RF-157: lo que el SICODI de la fijación puede resolver sin elegir el más parecido.
                varios, _ = _codigos_de_red(anexo2, nivel, a.subterranea, a.material, a.seccion_mm2, n, sub)
                if len(varios) > 1:
                    alternativas, regla = tuple((c, c) for c in varios), 'varios'
                elif not varios:
                    alternativas = codigos_de_la_familia(anexo2, nivel, a.subterranea, a.material, a.seccion_mm2, n,
                                                         sub)
                    regla = 'familia' if alternativas else ''
        clave = (cod, sec, origen, subfam, alternativas, regla)
        salida[clave] = salida.get(clave, 0.0) + a.longitud_m / 1000.0
        if por_tramo is not None:  # 108:RF-65: la partida de cada instalación, para las altas y bajas del art. 18
            por_tramo[a.existente.codigo] = ItemMetrado(cod, a.longitud_m / 1000.0, tension, sec, origen, subfam,
                                                        alternativas=alternativas, regla_alternativas=regla)
    return [ItemMetrado(c, km, tension, s, o, f, alternativas=alt, regla_alternativas=r)
            for (c, s, o, f, alt, r), km in sorted(salida.items())]


# ============================================================== formatos del Anexo 5 (A1, B1, C1 y D1) — 108:RF-24

ANEXO5_DEFECTO = Path(__file__).resolve().parents[4] / 'config' / 'vnr' / 'anexo5_formatos.json'


def cargar_anexo5(ruta: Path | str | None = None) -> dict:
    return json.loads(Path(ruta or ANEXO5_DEFECTO).read_text(encoding='utf-8'))


@dataclass(frozen=True)
class FilaFormato:
    grupo: str
    item: str
    descripcion: str
    unidad: str
    cantidad: float
    costo_unitario: float | None   # subtotal / cantidad (nota 2 del formato)
    subtotal_miles: float | None   # en miles de la moneda de los costos
    huecos: tuple[str, ...] = ()


@dataclass(frozen=True)
class Formato:
    codigo: str          # A1, B1, C1 o D1
    titulo: str
    ambito: str          # empresa, sector típico, sistema eléctrico o unidad de gestión
    moneda: str
    filas: tuple[FilaFormato, ...]
    sin_fila: tuple[str, ...]  # códigos VNR que el formato no tiene dónde poner
    #: 108:RF-85: el sector típico (B1) o el sistema eléctrico (C1) del formato, cuando la empresa tiene varios.
    clave: str = ''
    #: 108:RF-102: la cabecera del Anexo 5 (código y nombre de la empresa, máxima demanda total y del alumbrado, y
    #: el tipo de metrado: «adaptado» o «existente»); lo que el expediente no trae va vacío, nunca inventado.
    cabecera: tuple[tuple[str, str], ...] = ()

    @property
    def hoja(self) -> str:
        """El nombre del formato en el libro y en el resumen: «B1 2», «C1 SE01»; solo el código si no hay clave."""
        return f'{self.codigo} {self.clave}' if self.clave else self.codigo

    @property
    def total_miles(self) -> float | None:
        if any(f.huecos for f in self.filas):
            return None
        return sum(f.subtotal_miles or 0.0 for f in self.filas)


def fila_del_anexo2(codigo: str, anexo2: Mapping, subfamilia: str = '', item: str = '') -> tuple[str, str] | None:
    """(grupo, ítem del formato) del subcomponente del código en el Anexo 2 (el de su subfamilia si el código está en
    varios, como A1.1 y A1.3); la red subterránea de MT es «B»."""
    entradas = [c for c in anexo2['codigos'] if c['codigo'] == codigo]
    if subfamilia:
        entradas = [c for c in entradas if _n(c['subcomponente'].split(' ', 1)[-1]) == _n(subfamilia)] or entradas
    if item:                                   # 108:RF-150
        entradas = [c for c in entradas if c['subcomponente'].split()[0] == item] or entradas
    if not entradas:
        return None
    grupo, sub = entradas[0]['grupo'].split()[0], entradas[0]['subcomponente'].split()[0]
    return grupo, ('B' if grupo == '1' and sub == 'B1' else sub)


GUIA_TABLAS_DEFECTO = Path(__file__).resolve().parents[4] / 'config' / 'vnr' / 'guia_tablas.json'


def cargar_guia_tablas(ruta: Path | str | None = None) -> dict:
    """108:RF-96 a RF-108: las tablas de la Guía (Anexos 1, 3 y 4, arts. 19.1 y 45 a 49) que genera
    ``tools/normativa/generar_vnr_anexo3_ine.py`` del texto oficial."""
    return json.loads(Path(ruta or GUIA_TABLAS_DEFECTO).read_text(encoding='utf-8'))


#: 108:RF-102: el grupo de las conexiones en el formato. El Anexo 2 las numera «4 CONEXIONES» y el Anexo 5 usa el 4
#: para las INE: sin este cambio de nombre, un suministro caería en la fila de los terrenos.
GRUPO_CONEXIONES = 'C'
_ORDEN_GRUPOS = {'1': 0, '2': 1, '3': 2, GRUPO_CONEXIONES: 3, '4': 4}


def _filas_propias(guia: Mapping) -> list[dict]:
    """108:RF-102: las filas que el Formato N° 1 no trae y la Guía sí mide (Anexo 3): las estructuras de MT (1 D1) y de
    BT (3 A6.1 y A6.2), sin costo propio, y las conexiones (4 A1 y A2), con el suyo."""
    salida = []
    for g in guia['anexo3']['grupos']:
        for s in g['subcomponentes']:
            propia = (g['grupo'], s['codigo']) in {('1', 'D1'), ('3', 'A6.1'), ('3', 'A6.2')} or g['grupo'] == '4'
            if propia:
                salida.append({'grupo': GRUPO_CONEXIONES if g['grupo'] == '4' else g['grupo'], 'item': s['codigo'],
                               'descripcion': s['nombre'].capitalize(), 'unidad': s['unidad_metrado'].lower(),
                               'sin_costo': s['unidad_costo'] == '-'})
    return salida


def sin_costo_propio(codigo: str, anexo2: Mapping, subfamilia: str = '', guia: Mapping | None = None) -> str:
    """108:RF-102, RF-107: el motivo por el que la partida del código se mide sin valorizar: su subcomponente del Anexo 3
    tiene unidad de costo «-» (las estructuras 1 D1 y 3 A6.x, cuyo costo va en el de la red por km, y las subestaciones
    elevadoras o de seccionamiento 2 B1 y 2 B2). Vacío si tiene costo propio."""
    fila = fila_del_anexo2(codigo, anexo2, subfamilia)
    if fila is None:
        return ''
    grupo, sub = fila
    sub = 'B1' if grupo == '1' and sub == 'B' else sub
    guia = guia if guia is not None else cargar_guia_tablas()
    for g in guia['anexo3']['grupos']:
        if g['grupo'] == grupo:
            for s in g['subcomponentes']:
                if s['codigo'] == sub and s['unidad_costo'] == '-':
                    return (f'{grupo} {sub} sin costo propio en el Anexo 3 (unidad de costo «-», Tabla N° '
                            f'{g["tabla"]}): se mide sin valorizar')
    return ''


def _cabecera(cabecera: Mapping | None, tipo_metrado: str) -> tuple[tuple[str, str], ...]:
    c = dict(cabecera or {})
    filas = [('Código de la empresa', str(c.get('codigo_empresa') or '')),
             ('Nombre de la empresa', str(c.get('nombre_empresa') or '')),
             ('Máxima demanda total (kW)', '' if c.get('md_kw') is None else f'{float(c["md_kw"]):.2f}'),
             ('Máxima demanda del alumbrado público (kW)',
              '' if c.get('md_ap_kw') is None else f'{float(c["md_ap_kw"]):.2f}'),
             ('Tipo de metrado', tipo_metrado)]
    filas += [(str(k), str(v)) for k, v in c.get('extra', ())]
    return tuple(filas)


def formato_resumen(resultado: ResultadoVnr, anexo2: Mapping, anexo5: Mapping, *, codigo: str = 'A1',
                    ambito: str = '', moneda: str = '', clave: str = '', ine: Iterable[Formato] = (),
                    cabecera: Mapping | None = None, tipo_metrado: str = 'adaptado',
                    guia: Mapping | None = None) -> Formato:
    """El formato ``codigo`` (A1 empresa, B1 sector típico, C1 sistema eléctrico, D1 INE por unidad de gestión) con las
    filas del Formato N° 1 del Anexo 5: cantidad, costo (subtotal / cantidad) y subtotal en miles. Una fila con alguna
    partida sin costo lleva sus huecos y no tiene subtotal.

    108:RF-102: además, las filas que la Guía mide y el Formato N° 1 no trae (estructuras sin costo propio y conexiones,
    con su grupo «C»), la cabecera del Anexo 5 y, en el A1, el grupo 4 de las INE con lo de los D1 de ``ine``."""
    if codigo not in anexo5['formatos']:
        raise VnrGuiaError(f'formato {codigo} no está en el Anexo 5 ({", ".join(anexo5["formatos"])})')
    guia = guia if guia is not None else cargar_guia_tablas()
    acum: dict[tuple[str, str], list] = {}
    sin_fila = []
    if codigo != 'D1':
        for linea in resultado.lineas:
            fila = None if linea.item.codigo.startswith(SIN_CODIGO) else fila_del_anexo2(linea.item.fila_como  # 108:RF-156
                                                                                   or linea.item.codigo, anexo2,
                                                                                   linea.item.subfamilia,
                                                                                   linea.item.item)
            if fila is None:
                sin_fila.append(linea.item.codigo)
                continue
            if fila[0] == '4':                         # «4 CONEXIONES» del Anexo 2 (108:RF-102)
                fila = (GRUPO_CONEXIONES, fila[1])
            a = acum.setdefault(fila, [0.0, 0.0, [], [], 0])
            a[0] += linea.item.cantidad
            a[3].append(linea.item.codigo)
            if linea.item.sin_costo or linea.excluida:     # 108:RF-153: la conexión excluida se mide, sin valor
                a[4] += 1
            elif linea.subtotal is None:
                a[2].append(f'{linea.item.codigo}: {linea.motivo}')
            else:
                a[1] += linea.subtotal
    especificas = [] if codigo == 'D1' else [f for f in anexo5['filas'] if f['grupo'] != '4'] + _filas_propias(guia)
    if codigo == 'D1':
        especificas = [f for f in anexo5['filas'] if f['grupo'] == '4']
    especificas.sort(key=lambda f: (_ORDEN_GRUPOS.get(f['grupo'], 9), f['item']))
    filas = []
    usadas = set()
    for f in especificas:
        usadas.add((f['grupo'], f['item']))
        cant, sub, huecos, _, sin_costo = acum.get((f['grupo'], f['item']), (0.0, 0.0, [], [], 0))
        solo_metrado = bool(f.get('sin_costo')) or (sin_costo and not sub and not huecos)
        filas.append(FilaFormato(f['grupo'], f['item'], f['descripcion'], f['unidad'], cant,
                                 None if huecos or not cant or solo_metrado else sub / cant,
                                 None if huecos or solo_metrado else sub / 1000.0, tuple(huecos)))
    if codigo == 'A1':  # 108:RF-102: el grupo 4 (INE) del Formato N° 1, con lo de los D1 de cada unidad de gestión
        por_rubro: dict[str, list] = {}
        for d1 in ine:
            for fila_ine in d1.filas:
                r = por_rubro.setdefault(fila_ine.item[:1], [0.0, 0.0, []])
                r[0] += fila_ine.cantidad
                if fila_ine.huecos or fila_ine.subtotal_miles is None:
                    r[2].extend(fila_ine.huecos or (f'{d1.hoja} {fila_ine.item}: sin costo',))
                else:
                    r[1] += fila_ine.subtotal_miles
        if por_rubro:
            for f in (x for x in anexo5['filas'] if x['grupo'] == '4'):
                cant, miles, huecos = por_rubro.get(f['item'], (0.0, 0.0, []))
                filas.append(FilaFormato('4', f['item'], f['descripcion'], f['unidad'], cant,
                                         None if huecos or not cant else miles * 1000.0 / cant,
                                         None if huecos else miles, tuple(huecos)))
    for fila, a in acum.items():
        if fila not in usadas:
            sin_fila.extend(dict.fromkeys(a[3]))
    return Formato(codigo, anexo5['formatos'][codigo], ambito, moneda, tuple(filas), tuple(sin_fila), clave,
                   _cabecera(cabecera, tipo_metrado))


def formato_ine(ine_por_rubro: Mapping[str, tuple[float, float]], anexo5: Mapping, *, ambito: str = '',
                moneda: str = '') -> Formato:
    """Formato D1 (INE a nivel de unidad de gestión): ``ine_por_rubro`` = {ítem A-H del grupo 4: (cantidad, costo
    total)} con los costos de la empresa (art. 16.5)."""
    filas = []
    items = {f['item'] for f in anexo5['filas'] if f['grupo'] == '4'}
    ajenos = sorted(set(ine_por_rubro) - items)
    if ajenos:
        raise VnrGuiaError(f'rubros de INE {ajenos} no están en el Formato N° 4 ({", ".join(sorted(items))})')
    for f in anexo5['filas']:
        if f['grupo'] != '4':
            continue
        cant, total = ine_por_rubro.get(f['item'], (0.0, 0.0))
        filas.append(FilaFormato('4', f['item'], f['descripcion'], f['unidad'], cant,
                                 total / cant if cant else None, total / 1000.0))
    return Formato('D1', anexo5['formatos']['D1'], ambito, moneda, tuple(filas), ())


# ============================================================== altas y bajas (art. 18) — 108:RF-25

@dataclass(frozen=True)
class AltasBajas:
    altas: tuple[str, ...]
    bajas: tuple[str, ...]
    modificadas: tuple[str, ...]
    vnr_altas: ResultadoVnr
    vnr_bajas: ResultadoVnr
    vnr_modificadas_antes: ResultadoVnr
    vnr_modificadas_despues: ResultadoVnr

    @property
    def efecto(self) -> float | None:
        """Cambio del VNR del año: altas − bajas + (modificadas después − antes); sin total si queda un hueco."""
        partes = (self.vnr_altas.total, self.vnr_bajas.total, self.vnr_modificadas_antes.total,
                  self.vnr_modificadas_despues.total)
        if any(p is None for p in partes):
            return None
        a, b, m0, m1 = partes
        return a - b + (m1 - m0)


def altas_y_bajas(anterior: Mapping[str, ItemMetrado], actual: Mapping[str, ItemMetrado], tabla_costos,
                  sector_sicodi: str, registro: RegistroNormativo, *, fecha: str | None = None) -> AltasBajas:
    """Altas y bajas del año (art. 18) entre dos inventarios VNR de una empresa, cada uno {id de la instalación:
    partida}. Alta: id solo en el actual; baja: solo en el anterior; modificada: mismo id con otro código, cantidad o
    claves del SICODI. Todas se valoran con la misma tabla de costos para que el efecto sea comparable."""
    altas = tuple(sorted(set(actual) - set(anterior)))
    bajas = tuple(sorted(set(anterior) - set(actual)))
    modificadas = tuple(sorted(k for k in set(anterior) & set(actual) if anterior[k] != actual[k]))

    def vnr(items):
        return calcular_vnr(items, tabla_costos, sector_sicodi, registro, fecha=fecha)
    return AltasBajas(altas, bajas, modificadas, vnr([actual[k] for k in altas]), vnr([anterior[k] for k in bajas]),
                      vnr([anterior[k] for k in modificadas]), vnr([actual[k] for k in modificadas]))


#: Públicos para otros módulos (el estudio desde el inventario VNR-GIS lee los códigos al revés).
RAICES_ANEXO2 = _RAICES


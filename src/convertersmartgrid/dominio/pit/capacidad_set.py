"""Capacidad de los transformadores de potencia de cada SET, del F-202 del PIT vigente (042:RF-159).

Usuario, 2026-12-08: «el último PIT vigente debería tener las capacidades de los transformadores de potencia; esas van a
determinar implementar un transformador nuevo o una SET nueva». El F-202 («Identificación de las SET existentes que
superan la capacidad de diseño», del F-200 de la propuesta del PIT, RCD 217-2013) trae por SET y por año la máxima
demanda (``MAX. DEM.``) y la potencia instalada (``POT. INST. (MVA)``) de cada lado y tensión, con la descripción de
cada transformador y su año de fabricación. Aquí, sin E/S:

- :func:`capacidades_del_f202` lee esas filas (las de la hoja, tal como las da el lector): por SET y por tensión, la
  instalada y la demanda de cada año, sumando los transformadores de la misma tensión; un valor que no es número («TP
  Disponible», «Se rota a…») no suma y queda anotado;
- :func:`contrastar_con_vnr` pone al lado la ``PotInstalada`` de ``CentroTransformacion`` de VNR-GIS (kVA), casadas por
  el nombre sin «SET», «AT/MT» ni tildes, y dice la diferencia;
- :func:`definitivas_por_capacidad` da, para cada SET cuya demanda con las cargas nuevas pasa su capacidad firme, las tres
  definitivas que la escalera plantea: transformador nuevo, ampliación de la SET y SET nueva. La firme es la instalada
  menos el transformador mayor (N-1) si la tensión tiene dos o más; con uno solo, la instalada menos la reserva del
  perfil (``planificacion.reserva_set_pct``), y sin ella la instalada, con su aviso: no se supone una reserva.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

#: 042:RF-159: las tres definitivas de una SET que pasa su capacidad firme, en el orden en que se plantean.
DEFINITIVAS_DE_SET = ('transformador_nuevo', 'ampliacion_set', 'set_nueva')
#: Hasta esta tensión, el lado es de media tensión: el que alimenta los alimentadores del «Con proyecto».
MT_MAX_KV = 36.0
#: La fila de años del F-202 se reconoce por números enteros de cuatro cifras seguidos, no por un periodo fijo
#: (107:RF-11): el mismo lector vale para el formato de cualquier año.
_ANIO_MIN, _ANIO_MAX = 1000, 9999


class CapacidadError(ValueError):
    pass


def _normal(v: Any) -> str:
    texto = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().upper()
    return re.sub(r'\s+', ' ', texto).strip()


def nombre_de_set(v: Any) -> str:
    """«SET AT/MT VILLACURI» y «S.E. Villacurí» → «VILLACURI»: sin el prefijo, el nivel ni tildes."""
    t = re.sub(r'^NUEVA (?=SET?\b)', '', _normal(v))
    t = re.sub(r'\b(S\.?\s*E\.?\s*T?\.?|SET|SUBESTACION)\b', ' ', t)
    t = re.sub(r'\b(MAT|AT|MT|BT)(\s*/\s*(MAT|AT|MT|BT))*\b', ' ', t)
    return re.sub(r'[^A-Z0-9]+', ' ', t).strip()


def palabras_de_set(texto: Any) -> set[str]:
    """Las palabras que distinguen a una SET, sin artículos: «S.E. El Ángel» → {ANGEL}."""
    return {p for p in re.findall(r'[A-Z]{2,}', nombre_de_set(texto)) if p not in ('DE', 'DEL', 'EL', 'LA', 'LAS', 'LOS')}


def _numero(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


@dataclass
class CapacidadSet:
    """Una SET del F-202: por tensión (kV), la instalada y la demanda de cada año, y sus transformadores."""

    sistema: str
    nombre: str
    instalada: dict[float, dict[int, float]] = field(default_factory=dict)
    demanda: dict[float, dict[int, float]] = field(default_factory=dict)
    #: cada fila de instalada es un transformador, con su serie por año (Huarango: el de 20 MVA solo en 2022 y el de
    #: 50 MVA desde 2023; el N-1 de un año cuenta solo los que están ese año).
    transformadores: list[dict[str, Any]] = field(default_factory=list)
    filas: list[int] = field(default_factory=list)

    @property
    def clave(self) -> str:
        return nombre_de_set(self.nombre)

    def instalada_mt(self, anio: int) -> float | None:
        vals = [s[anio] for kv, s in self.instalada.items() if kv <= MT_MAX_KV and anio in s]
        return sum(vals) if vals else None


def _cabecera(filas: Sequence[Sequence[Any]]) -> tuple[int, dict[str, int], dict[int, int]]:
    for n, f in enumerate(filas):
        rot = [_normal(c) for c in f]
        if any(r.startswith('NOMBRE DE LA SET') for r in rot) and any(r.startswith('DESCRIPCION') for r in rot):
            col = {'sistema': next(i for i, r in enumerate(rot) if r.startswith('SISTEMA')),
                   'set': next(i for i, r in enumerate(rot) if r.startswith('NOMBRE DE LA SET')),
                   'descripcion': next(i for i, r in enumerate(rot) if r.startswith('DESCRIPCION')),
                   'lado': next(i for i, r in enumerate(rot) if r.startswith('TENSION'))}
            col['fabricacion'] = next((i for i, r in enumerate(rot) if 'FABRICACION' in r), col['lado'] + 2)
            for k in range(n + 1, min(n + 4, len(filas))):
                anios = {i: int(v) for i, v in enumerate(filas[k])
                         if (x := _numero(v)) is not None and x.is_integer() and _ANIO_MIN <= x <= _ANIO_MAX}
                if len(anios) >= 2:
                    nums = list(anios.values())
                    if nums == list(range(nums[0], nums[0] + len(nums))):
                        col['kv'] = next((i for i, v in enumerate(filas[k]) if _normal(v) == 'KV'), col['lado'] + 1)
                        return k, col, anios
            raise CapacidadError(f'F-202: sin la fila de años bajo la cabecera (fila {n + 1})')
    raise CapacidadError('F-202: sin la cabecera (NOMBRE DE LA SET y DESCRIPCIÓN)')


def _es_set(texto: str) -> bool:
    """¿El texto de la columna nombra una SET? El F-202 vigente escribe «NUEVA SET …» en las que aún no existen, y sin
    ese prefijo su capacidad se sumaba a la SET anterior."""
    return _normal(texto).startswith(('SET', 'S.E', 'SE ', 'SUBESTACION', 'NUEVA SET', 'NUEVA SE '))


def capacidades_del_f202(filas: Sequence[Sequence[Any]]) -> tuple[list[CapacidadSet], list[str]]:
    """042:RF-159: las SET del F-202 con su instalada y su demanda por tensión y año; y los avisos de lo que no suma."""
    k, col, anios = _cabecera(filas)
    sets: list[CapacidadSet] = []
    avisos: list[str] = []
    sistema, actual = '', None

    def celda(f, c):
        i = col[c]
        return f[i] if i < len(f) else None

    # El bloque de una SET empieza en su primera «MAX. DEM.», y su nombre puede venir filas más abajo (celda combinada):
    # sin mirar adelante, esa demanda se sumaba a la SET anterior.
    nombre_en: dict[int, str] = {}
    inicio, previa = None, ''
    for n in range(k + 1, len(filas)):
        desc = _normal(celda(filas[n], 'descripcion'))
        if not desc:
            continue
        es_max = desc.startswith('MAX') and 'DEM' in desc
        if es_max and not previa:
            inicio = n
        previa = 'max' if es_max else ''
        texto = str(celda(filas[n], 'set') or '').strip()
        if inicio is not None and _es_set(texto):
            nombre_en[inicio] = texto
            inicio = None
        elif _es_set(texto):
            nombre_en[n] = texto

    for n in range(k + 1, len(filas)):
        f = filas[n]
        if str(celda(f, 'sistema') or '').strip():
            sistema = str(celda(f, 'sistema')).strip()
        texto_set = str(celda(f, 'set') or '').strip()
        desc = _normal(celda(f, 'descripcion'))
        if not desc:
            continue
        if n in nombre_en:
            actual = CapacidadSet(sistema, nombre_en[n])
            sets.append(actual)
        if actual is None:
            continue
        kv = _numero(celda(f, 'kv'))
        if kv is None:
            avisos.append(f'fila {n + 1}: {actual.nombre} sin la tensión del lado')
            continue
        if desc.startswith('MAX') and 'DEM' in desc:
            destino = actual.demanda
        elif desc.startswith('POT') and 'INST' in desc:
            destino = actual.instalada
        else:
            continue                       # el factor de uso es la demanda entre la instalada: no es un dato aparte
        serie = destino.setdefault(kv, {})
        propia: dict[int, float] = {}
        textos = []
        for i, a in anios.items():
            v = f[i] if i < len(f) else None
            x = _numero(v)
            if x is None:
                if str(v or '').strip():
                    textos.append(f'{a}: {str(v).strip()}')
                continue
            serie[a] = serie.get(a, 0.0) + x
            propia[a] = x
        actual.filas.append(n + 1)
        if destino is actual.instalada:
            actual.transformadores.append({'descripcion': texto_set if not _es_set(texto_set) else '',
                                           'kv': kv, 'lado': str(celda(f, 'lado') or '').strip(),
                                           'fabricacion': _numero(celda(f, 'fabricacion')), 'fila': n + 1,
                                           'serie': propia, 'notas': textos})
        if textos:
            avisos.append(f'fila {n + 1}: {actual.nombre} a {kv:g} kV, sin número en ' + '; '.join(textos))
    if not sets:
        raise CapacidadError('F-202: ninguna SET bajo la cabecera')
    return sets, avisos


def contrastar_con_vnr(sets: Sequence[CapacidadSet], centros: Mapping[str, Mapping[str, Any]], anio: int
                       ) -> list[dict[str, Any]]:
    """042:RF-159: por SET, la instalada en MT del PIT en ``anio`` (MVA) y la ``PotInstalada`` de VNR-GIS (kVA → MVA),
    casadas por el nombre; la que solo está en una fuente se lista con la otra vacía."""
    vnr = {}
    for cod, c in centros.items():
        vnr.setdefault(nombre_de_set(c.get('nombre') or cod), []).append((cod, c))
    out, vistas = [], set()
    for s in sets:
        pares = vnr.get(s.clave, [])
        vistas.add(s.clave)
        kva = sum(float(c.get('kva') or 0.0) for _, c in pares) if pares else None
        pit = s.instalada_mt(anio)
        mva_vnr = None if kva is None else kva / 1000.0
        out.append({'set': s.nombre, 'clave': s.clave, 'sistema': s.sistema, 'anio': anio, 'pit_mva': pit,
                    'vnr_mva': mva_vnr, 'vnr_codigos': [cod for cod, _ in pares],
                    'diferencia_pct': (round(100.0 * (pit - mva_vnr) / mva_vnr, 3)
                                       if pit is not None and mva_vnr else None)})
    for clave, pares in sorted(vnr.items()):
        if clave not in vistas:
            out.append({'set': pares[0][1].get('nombre') or pares[0][0], 'clave': clave, 'sistema': '', 'anio': anio,
                        'pit_mva': None, 'vnr_mva': sum(float(c.get('kva') or 0.0) for _, c in pares) / 1000.0,
                        'vnr_codigos': [cod for cod, _ in pares], 'diferencia_pct': None})
    return out


def reserva_del_perfil(perfil: Mapping[str, Any] | None) -> float | None:
    """``planificacion.reserva_set_pct`` del perfil, de 0 a menos de 100; sin ella, ``None`` (no se supone)."""
    valor = ((perfil or {}).get('planificacion') or {}).get('reserva_set_pct')
    if valor is None:
        return None
    x = _numero(valor)
    if x is None or not 0 <= x < 100:
        raise CapacidadError(f'planificacion.reserva_set_pct va de 0 a menos de 100, no {valor!r}')
    return x


def capacidad_firme(s: CapacidadSet, kv: float, anio: int, reserva_pct: float | None) -> tuple[float | None, str]:
    """La firme de una tensión: N-1 con dos o más transformadores; con uno, la instalada menos la reserva del perfil."""
    inst = s.instalada.get(kv, {}).get(anio)
    if inst is None:
        return None, f'{s.nombre} a {kv:g} kV: sin instalada en {anio}'
    unidades = [t['serie'][anio] for t in s.transformadores if t['kv'] == kv and t['serie'].get(anio)]
    if len(unidades) >= 2:
        return inst - max(unidades), 'N-1: la instalada menos el transformador mayor'
    if reserva_pct is None:
        return inst, 'un transformador y el perfil sin planificacion.reserva_set_pct: la instalada, sin reserva'
    return inst * (1.0 - reserva_pct / 100.0), f'un transformador: la instalada menos el {reserva_pct:g} % de reserva'


#: 042:RF-159: semejanza mínima de la escritura para casar una SET de la red con la del F-202 (NASCA ↔ NAZCA, 0,8).
SEMEJANZA_MIN_SET = 0.8


def clave_en_el_f202(nombre: Any, por_clave: Mapping[str, Any]) -> tuple[str | None, str]:
    """042:RF-159: la SET del F-202 de una SET de la red y cómo se casó (vacío si por su nombre exacto).

    La red y el F-202 no la escriben igual: Nasca (2026-12-10) tenía sus cargas nuevas en «Nasca» y «Llipata» y el F-202
    trae «SET AT/MT NAZCA» y «SET AT/MT LLIPATA(Palpa)»; las 27,4 MVA no sumaban a ninguna SET. Por orden: el nombre
    exacto; las palabras sin lo que va entre paréntesis; y la escritura cercana (``SEMEJANZA_MIN_SET``), solo si una
    única SET la tiene. Sin una sola, ninguna: se dice y no se suma."""
    from difflib import SequenceMatcher

    clave = nombre_de_set(nombre)
    if not clave:
        return None, ''
    if clave in por_clave:
        return clave, ''
    base = lambda t: re.sub(r'\s+', ' ', re.sub(r'\([^)]*\)', ' ', str(t))).strip()   # noqa: E731
    propio = nombre_de_set(base(_normal(nombre)))
    sin_parentesis = [k for k in por_clave if nombre_de_set(base(_normal(getattr(por_clave[k], 'nombre', k)))) == propio]
    if len(sin_parentesis) == 1:
        return sin_parentesis[0], 'sin lo que va entre paréntesis'
    if propio.isdigit():
        return None, 'solo su código'
    parecidas = [k for k in por_clave
                 if SequenceMatcher(None, propio, nombre_de_set(base(_normal(getattr(por_clave[k], 'nombre', k)))))
                 .ratio() >= SEMEJANZA_MIN_SET]
    if len(parecidas) == 1:
        return parecidas[0], 'por su escritura cercana'
    return None, ('más de una SET con escritura cercana' if parecidas else '')


def demanda_con_cargas_nuevas(sets: Sequence[CapacidadSet], nuevas_mva: Mapping[str, float | Mapping[float, float]],
                              anio: int) -> tuple[dict[str, dict[float, float]], list[str]]:
    """042:RF-159: la demanda de cada SET en ``anio`` para :func:`definitivas_por_capacidad`: la máxima del F-202 en su
    media tensión más la de sus cargas nuevas (``nuevas_mva``: nombre de la SET → MVA, o → {kV del alimentador: MVA}).
    Con la tensión de su alimentador, la carga entra por la MT de la SET más cercana a ella (Nasca, 2026-12-10: NAZCA y
    LLIPATA tienen 10 y 23 kV y sus cargas nuevas cuelgan de alimentadores de 22,9 kV). Sin ella y con más de una MT,
    no se reparte a ojo y se avisa, igual que una SET de las cargas nuevas que el F-202 no trae."""
    por_clave = {s.clave: s for s in sets}
    sumar: dict[str, dict[float | None, float]] = {}
    avisos: list[str] = []
    for nombre, mva in nuevas_mva.items():
        clave, como = clave_en_el_f202(nombre, por_clave)
        if clave is None:
            avisos.append(f'{nombre}: tiene cargas nuevas y no está en el F-202' + (f' ({como})' if como else ''))
            continue
        if como:
            avisos.append(f'{nombre}: sus cargas nuevas van a «{por_clave[clave].nombre}» del F-202 ({como})')
        por_kv = mva.items() if isinstance(mva, Mapping) else [(None, mva)]
        destino = sumar.setdefault(clave, {})
        for kv, v in por_kv:
            k = float(kv) if kv else None
            destino[k] = destino.get(k, 0.0) + float(v)
    demanda: dict[str, dict[float, float]] = {}
    for s in sets:
        mt = {kv: serie[anio] for kv, serie in s.demanda.items() if kv <= MT_MAX_KV and anio in serie}
        if not mt:
            continue
        fila = dict(mt)
        for kv, extra in (sumar.get(s.clave) or {}).items():
            if kv is not None:
                fila[min(mt, key=lambda t: abs(t - kv))] += extra
            elif len(mt) == 1:
                fila[next(iter(mt))] += extra
            else:
                avisos.append(f'{s.nombre}: varias tensiones de MT ({", ".join(f"{t:g}" for t in sorted(mt))} kV) y '
                              f'cargas nuevas ({extra:.2f} MVA) sin la tensión de su alimentador: no se reparten')
        demanda[s.nombre] = fila
    return demanda, avisos


def definitivas_por_capacidad(sets: Sequence[CapacidadSet], demanda: Mapping[str, Mapping[float, float]], anio: int,
                              *, reserva_pct: float | None = None,
                              vinculantes: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """042:RF-159: ``demanda`` es la de cada SET con las cargas nuevas (por nombre, y por tensión en MVA). Las
    ``vinculantes`` (las inversiones aprobadas del PIT, ``{set, kv, mva, anio}``) suman a la instalada desde su año.
    Devuelve las SET que pasan su firme, cada una con las tres definitivas (:data:`DEFINITIVAS_DE_SET`) y el exceso
    que tienen que cubrir; y los avisos."""
    if reserva_pct is not None and not 0 <= float(reserva_pct) < 100:
        raise CapacidadError(f'planificacion.reserva_set_pct va de 0 a 100, no {reserva_pct!r}')
    por_clave = {s.clave: s for s in sets}
    extra: dict[tuple[str, float], float] = {}
    for v in vinculantes:
        if int(v['anio']) <= anio:
            k = (nombre_de_set(v['set']), float(v['kv']))
            extra[k] = extra.get(k, 0.0) + float(v['mva'])
    pasan, avisos = [], []
    for nombre, por_kv in demanda.items():
        s = por_clave.get(nombre_de_set(nombre))
        if s is None:
            avisos.append(f'{nombre}: no está en el F-202')
            continue
        for kv, mva in sorted(por_kv.items()):
            firme, como = capacidad_firme(s, float(kv), anio, reserva_pct)
            if firme is None:
                avisos.append(como)
                continue
            firme += extra.get((s.clave, float(kv)), 0.0)
            if 'sin reserva' in como:
                avisos.append(f'{s.nombre} a {float(kv):g} kV: {como}')
            if mva > firme:
                pasan.append({'set': s.nombre, 'sistema': s.sistema, 'kv': float(kv), 'anio': anio,
                              'demanda_mva': round(mva, 6), 'firme_mva': round(firme, 6), 'firme': como,
                              'exceso_mva': round(mva - firme, 6),
                              'definitivas': [{'obra': o, 'set': s.nombre, 'kv': float(kv),
                                               'mva_minimo': round(mva - firme, 6), 'plazo': 'definitiva'}
                                              for o in DEFINITIVAS_DE_SET]})
    return {'anio': anio, 'pasan': pasan, 'avisos': avisos}

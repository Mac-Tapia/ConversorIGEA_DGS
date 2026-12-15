"""Actualización por diferencias de la red de un proyecto con un archivo más nuevo (022:RF-98 a RF-101).

Pisco (2026-12-03): el archivo de la red del 23-10 traía PO101 con su fuente de la SET 35, 7 SED, 18 tramos y 5
seccionadores más que el del 03-08; reconvertir el sistema entero perdía en el proyecto nuevo los bancos y los 2 cables
en paralelo que el usuario había puesto a mano en «Sin proyecto». El usuario: «si ya tenía todas las modificaciones
manuales… no se debe perder; ahí se debió integrar lo que se haya actualizado… sin necesidad de reconvertir todo en
bloque», «esto debe ser cada vez que se haga la actualización de sistemas».

Puro: compara dos DGS ya leídos (``adaptadores.validate.parse_dgs``), el del proyecto y el del archivo nuevo, de la
misma fuente y cualquiera que sea (TXT, MDB o VNR-GIS). Los tramos, las SED, las cargas, los seccionadores, las fuentes y
los alimentadores se identifican por su nombre; las barras, por su nombre o, si el conversor las numeró de otra manera
(en Pisco 1 195 de 1 301 estaban en el mismo sitio con otro número), por su posición GPS y su tensión.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from convertersmartgrid.dominio import catalogo_pf

#: Clases que se comparan por su nombre, con los atributos de la red base que cuentan como cambio (115:RF-2: del
#: catálogo de DIgSILENT, no de una lista propia).
POR_NOMBRE: dict[str, tuple[str, ...]] = catalogo_pf.por_nombre()
#: Clases cuyo tipo (``typ_id``) se compara por el nombre del tipo.
CON_TIPO: dict[str, str] = catalogo_pf.con_tipo()
#: 115:RF-3: entre la carpeta y el nombre de un objeto cuyo nombre se repite (``SET 33\B_10kV``). Es el separador de
#: los nombres completos de DIgSILENT, así que ningún ``loc_name`` lo lleva.
SEPARADOR_CARPETA = '\\'


def nombre_y_carpeta(clave: str) -> tuple[str, str | None]:
    """``'SET 33\\B_10kV'`` → ``('B_10kV', 'SET 33')``; un nombre sin carpeta → ``(nombre, None)``."""
    carpeta, sep, nombre = clave.partition(SEPARADOR_CARPETA)
    return (nombre, carpeta) if sep else (clave, None)


#: Distancia (m) hasta la que una barra con otro nombre es la misma barra.
TOLERANCIA_GPS_M = 5.0
METROS_POR_GRADO = 111_000.0


@dataclass
class Diferencias:
    """Lo que el archivo nuevo trae frente al proyecto."""

    nuevos: dict[str, list[str]] = field(default_factory=dict)
    quitados: dict[str, list[str]] = field(default_factory=dict)
    cambiados: dict[str, dict[str, dict[str, tuple[Any, Any]]]] = field(default_factory=dict)
    #: Barra del archivo nuevo → la misma barra en el proyecto (por nombre o por GPS).
    barras: dict[str, str] = field(default_factory=dict)
    barras_por_gps: int = 0
    #: 115:RF-3: clase → nombres que un DGS repite (el nombre solo es único en su carpeta); se emparejan por su carpeta
    #: (``carpeta\nombre``) y se dicen.
    repetidos: dict[str, list[str]] = field(default_factory=dict)
    #: 115:RF-3: clase → ``carpeta\nombre`` que se repite dentro de la misma carpeta: no se comparan.
    ambiguos: dict[str, list[str]] = field(default_factory=dict)
    #: 022:RF-121: clase → {nombre en el proyecto: nombre en el archivo nuevo} de lo que solo cambió de nombre.
    renombrados: dict[str, dict[str, str]] = field(default_factory=dict)

    def vacio(self) -> bool:
        return (not any(self.nuevos.values()) and not any(self.cambiados.values())
                and not any(self.renombrados.values()))

    def a_dict(self) -> dict[str, Any]:
        return {'nuevos': self.nuevos, 'quitados': self.quitados,
                'cambiados': {c: {n: {a: list(v) for a, v in d.items()} for n, d in x.items()}
                              for c, x in self.cambiados.items()},
                'barras': self.barras, 'barras_por_gps': self.barras_por_gps, 'repetidos': self.repetidos,
                'ambiguos': self.ambiguos, 'renombrados': self.renombrados}

    def resumen(self) -> str:
        partes = []
        # 115:RF-1: las clases y su nombre, del catálogo; las cargas no, que su P y su Q del archivo no son la red
        # (022:RF-104) y en Pisco eran 380 «cambiadas» que tapaban lo demás.
        for clase, (_uno, varios, _fem) in catalogo_pf.nombres_para_el_operador().items():
            if catalogo_pf.clase(clase)['rol'] == 'demanda':
                continue
            n, c, q = (len(self.nuevos.get(clase) or []), len(self.cambiados.get(clase) or {}),
                       len(self.quitados.get(clase) or []))
            if n or c or q:
                partes.append(f'{varios}: {n} nuevos, {c} cambiados, {q} quitados')
        if r := sum(len(v) for v in self.renombrados.values()):
            partes.append(f'{r} objetos renombrados (red, SET, barras o fuente)')
        return '; '.join(partes) or 'sin diferencias'


def _filas(dgs: Mapping[str, Any], clase: str) -> list[dict[str, str]]:
    return list((dgs.get(clase) or {}).get('rows_dict') or [])


def _tipos(dgs: Mapping[str, Any]) -> dict[str, str]:
    return {r.get('FID'): r.get('loc_name') for c in set(CON_TIPO.values()) for r in _filas(dgs, c)}


def _repetidos(filas: Iterable[Mapping[str, Any]]) -> set[str]:
    vistos: set[str] = set()
    out: set[str] = set()
    for r in filas:
        n = r.get('loc_name')
        if n:
            (out if n in vistos else vistos).add(n)
    return out


def _num(x: Any) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _igual(a: Any, b: Any) -> bool:
    x, y = _num(a), _num(b)
    if x is not None and y is not None:
        return abs(x - y) <= 1e-6 * max(1.0, abs(x), abs(y))
    return (a or '') == (b or '')


class _Claves:
    """Las filas de un DGS por su clave de comparación (115:RF-3): su nombre o, si el nombre se repite en alguno de los
    dos DGS, ``carpeta\\nombre`` con la carpeta de su ``fold_id`` (la red o la subestación). DGS_Documentation p. 52:
    el nombre solo es único dentro de su carpeta; en Pisco (2026-12-03) la barra «B_10kV» de la SET 33 y la de la SET
    31 se tomaban por la misma."""

    def __init__(self, dgs: Mapping[str, Any], repetidos: Mapping[str, set[str]]) -> None:
        self.dgs, self.repetidos = dgs, repetidos
        self._carpetas: dict[str, str] | None = None
        self._por_clase: dict[str, tuple[dict[str, dict[str, str]], dict[str, str], set[str]]] = {}

    def _carpeta(self, fid: str | None) -> str:
        if self._carpetas is None:                   # solo si algún nombre se repite
            self._carpetas = {r['FID']: r.get('loc_name') or '' for t in self.dgs.values() if isinstance(t, Mapping)
                              for r in t.get('rows_dict') or () if r.get('FID')}
        return self._carpetas.get(fid or '', '')

    def de(self, clase: str) -> tuple[dict[str, dict[str, str]], dict[str, str], set[str]]:
        """(clave → fila, FID → clave, claves repetidas en su misma carpeta, que no se comparan)."""
        if clase not in self._por_clase:
            filas: dict[str, dict[str, str]] = {}
            ambiguas: set[str] = set()
            de_fid: dict[str, str] = {}
            repetidos = self.repetidos.get(clase) or set()
            for r in _filas(self.dgs, clase):
                n = r.get('loc_name')
                if not n:
                    continue
                clave = (f'{self._carpeta(r.get("fold_id"))}{SEPARADOR_CARPETA}{n}' if n in repetidos else n)
                if clave in filas:
                    ambiguas.add(clave)
                filas[clave] = r
                if r.get('FID'):
                    de_fid[r['FID']] = clave
            self._por_clase[clase] = (filas, de_fid, ambiguas)
        return self._por_clase[clase]


def _barras(claves: _Claves, fuera: set[str] = frozenset()
            ) -> dict[str, tuple[float | None, float | None, float | None]]:
    filas, _fid, _amb = claves.de('ElmTerm')
    return {k: (_num(r.get('GPSlat')), _num(r.get('GPSlon')), _num(r.get('uknom')))
            for k, r in filas.items() if k not in fuera}


def emparejar_barras(viejas: Mapping[str, tuple], nuevas: Mapping[str, tuple],
                     tolerancia_m: float = TOLERANCIA_GPS_M) -> tuple[dict[str, str], int]:
    """Cada barra del archivo nuevo con la misma del proyecto: por nombre o, si no, la más cercana de la misma tensión a
    menos de ``tolerancia_m``, sin usar dos veces una del proyecto. Devuelve (nueva → vieja, cuántas por GPS)."""
    def con_gps(x: tuple) -> bool:
        return x[0] is not None and x[1] is not None and not (x[0] == 0.0 and x[1] == 0.0)

    def metros(a: tuple, b: tuple) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1]) * METROS_POR_GRADO

    # Pisco, 2026-12-03: el TXT del 23-10 reusó números de nodo para otros nodos (el 19952 nuevo era el 20592 viejo):
    # el mismo nombre es la misma barra solo si está en el mismo sitio y a la misma tensión (o si alguna no tiene GPS).
    pares = {n: n for n in nuevas if n in viejas and _igual(viejas[n][2], nuevas[n][2]) and (
        not con_gps(viejas[n]) or not con_gps(nuevas[n]) or metros(viejas[n], nuevas[n]) <= tolerancia_m)}
    libres = {v: viejas[v] for v in viejas if v not in pares.values() and con_gps(viejas[v])}
    paso = tolerancia_m / METROS_POR_GRADO
    rejilla: dict[tuple[int, int], list[str]] = {}
    for v, (la, lo, _kv) in libres.items():
        rejilla.setdefault((int(la // paso), int(lo // paso)), []).append(v)
    # Todas las parejas posibles, de la más cercana a la más lejana: con nodos a 1,5 m uno de otro, la que coincide a
    # 0 m gana (de una en una, la primera nueva se quedaba con la vieja de su vecina).
    candidatas: list[tuple[float, str, str]] = []
    for n in set(nuevas) - set(pares):
        if not con_gps(nuevas[n]):
            continue
        la, lo, kv = nuevas[n]
        i, j = int(la // paso), int(lo // paso)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for v in rejilla.get((i + di, j + dj), ()):
                    dist = metros(libres[v], nuevas[n])
                    if dist <= tolerancia_m and _igual(libres[v][2], kv):
                        candidatas.append((dist, n, v))
    usadas: set[str] = set()
    por_gps = 0
    for _dist, n, v in sorted(candidatas):
        if n in pares or v in usadas:
            continue
        pares[n] = v
        usadas.add(v)
        por_gps += 1
    return pares, por_gps


def _extremos(claves: _Claves, clase: str) -> dict[str, dict[str, tuple[str, str]]]:
    """De cada elemento de ``clase`` por su clave: lado (``obj_bus``) → (barra, fases del cubículo ``it2p1,2,3``)."""
    barras, elementos = claves.de('ElmTerm')[1], claves.de(clase)[1]
    out: dict[str, dict[str, tuple[str, str]]] = {}
    for c in _filas(claves.dgs, 'StaCubic'):
        nombre, barra = elementos.get(c.get('obj_id')), barras.get(c.get('fold_id'))
        if nombre and barra:
            fases = ','.join(str(c.get(k) or '0') for k in ('it2p1', 'it2p2', 'it2p3'))
            out.setdefault(nombre, {})[str(c.get('obj_bus') or '0')] = (barra, fases)
    return out


def diferencias(viejo: Mapping[str, Any], nuevo: Mapping[str, Any]) -> Diferencias:
    """Lo nuevo, lo cambiado y lo quitado del DGS ``nuevo`` frente al del proyecto (``viejo``).

    De lo que ya existe cuenta también (022:RF-102) la técnica de fases de sus barras (``phtech``) y, de cada lado de
    un elemento, su barra (``barraN``: la del proyecto → la del archivo nuevo) y las fases de su cubículo (``fasesN``).
    """
    out = Diferencias()
    # 115:RF-3: un nombre repetido en alguno de los dos DGS se empareja por su carpeta y nombre, no con el primero que
    # aparezca, y se dice; dos del mismo nombre en la misma carpeta no se comparan.
    repetidos: dict[str, set[str]] = {}
    for clase in ('ElmTerm', *POR_NOMBRE):
        r = _repetidos(_filas(viejo, clase)) | _repetidos(_filas(nuevo, clase))
        if r:
            repetidos[clase] = r
            out.repetidos[clase] = sorted(r)
    cv, cn = _Claves(viejo, repetidos), _Claves(nuevo, repetidos)

    def sin_ambiguos(clase: str) -> set[str]:
        fuera = cv.de(clase)[2] | cn.de(clase)[2]
        if fuera:
            out.ambiguos[clase] = sorted(fuera)
        return fuera

    fuera_barras = sin_ambiguos('ElmTerm')
    barras_v, barras_n = _barras(cv, fuera_barras), _barras(cn, fuera_barras)
    out.barras, out.barras_por_gps = emparejar_barras(barras_v, barras_n)
    out.nuevos['ElmTerm'] = sorted(set(barras_n) - set(out.barras))
    out.quitados['ElmTerm'] = sorted(set(barras_v) - set(out.barras.values()))
    fases_v = {k: r.get('phtech') for k, r in cv.de('ElmTerm')[0].items()}
    fases_n = {k: r.get('phtech') for k, r in cn.de('ElmTerm')[0].items()}
    out.cambiados['ElmTerm'] = {v: {'phtech': (fases_v.get(v), fases_n.get(n))} for n, v in sorted(out.barras.items())
                                if not _igual(fases_v.get(v), fases_n.get(n))}
    tipos_v, tipos_n = _tipos(viejo), _tipos(nuevo)
    for clase, atributos in POR_NOMBRE.items():
        fuera = sin_ambiguos(clase)
        a = {k: r for k, r in cv.de(clase)[0].items() if k not in fuera}
        b = {k: r for k, r in cn.de(clase)[0].items() if k not in fuera}
        out.nuevos[clase] = sorted(set(b) - set(a))
        out.quitados[clase] = sorted(set(a) - set(b))
        cambios: dict[str, dict[str, tuple[Any, Any]]] = {}
        ext_v, ext_n = _extremos(cv, clase), _extremos(cn, clase)
        for nombre in sorted(set(a) & set(b)):
            d = {k: (a[nombre].get(k), b[nombre].get(k)) for k in atributos
                 if not _igual(a[nombre].get(k), b[nombre].get(k))}
            if clase in CON_TIPO:
                ta, tb = tipos_v.get(a[nombre].get('typ_id')), tipos_n.get(b[nombre].get('typ_id'))
                if (ta or '') != (tb or ''):
                    d['tipo'] = (ta, tb)
            for lado, (barra_n, fases_bn) in sorted((ext_n.get(nombre) or {}).items()):
                barra_v, fases_bv = (ext_v.get(nombre) or {}).get(lado, (None, None))
                if barra_v is None:
                    continue
                if out.barras.get(barra_n) != barra_v:     # otra barra, no la misma renumerada
                    d[f'barra{lado}'] = (barra_v, barra_n)
                if fases_bv != fases_bn:
                    d[f'fases{lado}'] = (fases_bv, fases_bn)
            if d:
                cambios[nombre] = d
        out.cambiados[clase] = cambios
    _renombres(viejo, nuevo, cv, cn, out)                                  # 022:RF-121
    return out


def _por_carpeta(claves: _Claves) -> dict[str, list[str]]:
    """``fold_id`` → las claves de las barras que contiene (su subestación o su red)."""
    out: dict[str, list[str]] = {}
    for clave, r in claves.de('ElmTerm')[0].items():
        out.setdefault(r.get('fold_id') or '', []).append(clave)
    return out


def _renombres(viejo: Mapping[str, Any], nuevo: Mapping[str, Any], cv: _Claves, cn: _Claves,
               out: Diferencias) -> None:
    """022:RF-121: lo que solo cambió de nombre, en ``out.renombrados``, y fuera de lo nuevo y lo quitado.

    Pisco, 2026-12-07: la SET de PO101, «SET 35 Pampa de Ocas», cambió de nombre en el perfil. Con el nombre cambiado, su red,
    su subestación, su barra y su fuente salían como nuevas y las de antes como quitadas: la actualización habría copiado
    una segunda fuente y dejado la vieja. Una subestación es la misma si sus barras son las de una sola subestación del
    proyecto (por nombre o por su sitio, RF-98); sus barras con otro nombre, también; una fuente, si está en la misma
    barra; una red, la de una subestación o una fuente renombradas, si su nombre viejo ya no está.
    """
    ren: dict[str, dict[str, str]] = {c: {} for c in catalogo_pf.renombrables()}
    subs_v = {r['FID']: r for r in _filas(viejo, 'ElmSubstat') if r.get('FID')}
    subs_n = {r['FID']: r for r in _filas(nuevo, 'ElmSubstat') if r.get('FID')}
    nombres_v = {r.get('loc_name') for r in subs_v.values()}
    nombres_n = {r.get('loc_name') for r in subs_n.values()}
    bv, bn = _por_carpeta(cv), _por_carpeta(cn)
    redes: list[tuple[str | None, str | None]] = []
    for fn, rn in subs_n.items():
        suyas = bn.get(fn) or []
        viejas = {out.barras.get(c) for c in suyas}
        if rn.get('loc_name') in nombres_v or not suyas or None in viejas:
            continue
        cand = [fv for fv, rv in subs_v.items()
                if rv.get('loc_name') not in nombres_n and set(bv.get(fv) or []) == viejas]
        if len(cand) != 1:
            continue
        rv = subs_v[cand[0]]
        ren['ElmSubstat'][rv['loc_name']] = rn['loc_name']
        for c in suyas:
            if out.barras[c] != c:
                ren['ElmTerm'][out.barras[c]] = c
        redes.append((rv.get('fold_id'), rn.get('fold_id')))
    ext_v, ext_n = _extremos(cv, 'ElmXnet'), _extremos(cn, 'ElmXnet')
    filas_xv, filas_xn = cv.de('ElmXnet')[0], cn.de('ElmXnet')[0]
    for n in list(out.nuevos.get('ElmXnet') or []):
        lados = {lado: out.barras.get(b) for lado, (b, _f) in (ext_n.get(n) or {}).items()}
        if not lados or None in lados.values():
            continue
        cand = [q for q in out.quitados.get('ElmXnet') or [] if q not in ren['ElmXnet']
                and {lado: b for lado, (b, _f) in (ext_v.get(q) or {}).items()} == lados]
        if len(cand) != 1:
            continue
        ren['ElmXnet'][cand[0]] = n
        out.nuevos['ElmXnet'].remove(n)
        out.quitados['ElmXnet'].remove(cand[0])
        redes.append(((filas_xv.get(cand[0]) or {}).get('fold_id'), (filas_xn.get(n) or {}).get('fold_id')))
    redes_v = {r['FID']: r.get('loc_name') for r in _filas(viejo, 'ElmNet') if r.get('FID')}
    redes_n = {r['FID']: r.get('loc_name') for r in _filas(nuevo, 'ElmNet') if r.get('FID')}
    for fv, fn in redes:
        nv, nn = redes_v.get(fv or ''), redes_n.get(fn or '')
        if nv and nn and nv != nn and nv not in redes_n.values() and nn not in redes_v.values():
            ren['ElmNet'][nv] = nn
    out.renombrados = {k: v for k, v in ren.items() if v}


#: Atributos de una carga que son solo la demanda del archivo, no la red (022:RF-104): los de operación del catálogo
#: que se comparan (115:RF-2).
SOLO_DEMANDA = catalogo_pf.comparados_de_operacion('ElmLod')

#: Clases que un alimentador recorre desde su cabecera (115:RF-2).
CLASES_DE_RED = catalogo_pf.clases_del_alimentador()


def alimentadores_de(dgs: Mapping[str, Any]) -> dict[tuple[str, str], set[str]]:
    """De cada elemento del DGS, ``(clase, nombre)`` → los alimentadores que llegan a él (022:RF-104).

    Cada alimentador se recorre desde el elemento de su cubículo de cabecera, sin volver a ninguna barra de cabecera (la
    de la SET, de la que salen todos) ni cruzar un seccionador abierto, que queda en los dos alimentadores que separa.
    """
    filas = {c: _filas(dgs, c) for c in CLASES_DE_RED}
    clase_de = {r['FID']: (c, r.get('loc_name') or '') for c, rs in filas.items() for r in rs if r.get('FID')}
    abiertos = {r['FID'] for r in filas['ElmCoup'] if str(r.get('on_off') or '1').strip() in ('0', '0.0')}
    # 022:RF-140 (Chincha, 2026-12-13): el punto abierto de un tramo (el de la reconstrucción por medida, 022:RF-59, y
    # cualquier seccionador de la fuente) va en el DGS como un StaSwitch abierto en el cubículo del tramo; sin mirarlo,
    # el recorrido lo cruzaba y las SED que la reconstrucción pasó de TM105 a TM103 quedaban en los dos, y el plan de
    # la calibración paraba con ASIGNACION_SED_AMBIGUA.
    cubiculos_abiertos = {r.get('fold_id') for r in _filas(dgs, 'StaSwitch')
                          if str(r.get('on_off') or '1').strip() in ('0', '0.0')}
    barras_de: dict[str, list[str]] = {}
    elementos_en: dict[str, list[str]] = {}
    cubiculo: dict[str, tuple[str, str]] = {}
    for c in _filas(dgs, 'StaCubic'):
        barra, elemento = c.get('fold_id'), c.get('obj_id')
        if barra and elemento:
            cubiculo[c['FID']] = (barra, elemento)
            if c['FID'] in cubiculos_abiertos:
                # El elemento llega hasta su cubículo abierto, sin pasar a la barra (ni la barra a él).
                continue
            barras_de.setdefault(elemento, []).append(barra)
            elementos_en.setdefault(barra, []).append(elemento)
    cabeceras = {f.get('loc_name'): cubiculo[f['obj_id']] for f in _filas(dgs, 'ElmFeeder')
                 if f.get('obj_id') in cubiculo}
    barras_cabecera = {b for b, _e in cabeceras.values()}
    out: dict[tuple[str, str], set[str]] = {}
    for alimentador, (_barra0, elemento0) in sorted(cabeceras.items()):
        vistos, pila = {elemento0}, [elemento0]
        while pila:
            e = pila.pop()
            if e in clase_de:
                out.setdefault(clase_de[e], set()).add(alimentador)
            if e in abiertos and e != elemento0:
                continue
            for barra in barras_de.get(e) or []:
                if barra in barras_cabecera or barra in vistos:
                    continue
                vistos.add(barra)
                out.setdefault(clase_de.get(barra, ('ElmTerm', barra)), set()).add(alimentador)
                for siguiente in elementos_en.get(barra) or []:
                    if siguiente not in vistos:
                        vistos.add(siguiente)
                        pila.append(siguiente)
    return out


#: Cómo se nombra cada clase del DGS en el resumen al operador (022:RF-105): singular, plural y si es femenino, del
#: catálogo (115:RF-1).
_NOMBRE_CLASE = catalogo_pf.nombres_para_el_operador()


def _conteo(motivos: Iterable[str]) -> dict[str, dict[str, int]]:
    """``{'nuevo': {'ElmTr2': 5, …}, 'cambiado': {…}, 'quitado': {…}}`` a partir de «que clase nombre»."""
    out: dict[str, dict[str, int]] = {}
    for m in motivos:
        que, clase = m.split(' ', 2)[:2]
        out.setdefault(que, {})
        out[que][clase] = out[que].get(clase, 0) + 1
    return out


def frase_conteo(conteo: Mapping[str, Mapping[str, int]]) -> str:
    """«5 SED nuevas, 11 tramos nuevos; cambian 1 SED y 3 tramos; se quitan 4 tramos» (022:RF-105)."""
    orden = list(_NOMBRE_CLASE)

    def lista(por_clase: Mapping[str, int], *, nuevo: bool = False) -> list[str]:
        out = []
        for clase, n in sorted(por_clase.items(), key=lambda x: orden.index(x[0]) if x[0] in orden else 99):
            uno, varios, fem = _NOMBRE_CLASE.get(clase, (clase, clase, False))
            texto = f'{n} {uno if n == 1 else varios}'
            if nuevo:
                texto += ' nuev' + ('a' if fem else 'o') + ('' if n == 1 else 's')
            out.append(texto)
        return out

    partes = []
    if conteo.get('nuevo'):
        partes.append(', '.join(lista(conteo['nuevo'], nuevo=True)))
    if conteo.get('cambiado'):
        partes.append('cambian ' + ', '.join(lista(conteo['cambiado'])))
    if conteo.get('quitado'):
        partes.append('se quitan ' + ', '.join(lista(conteo['quitado'])))
    return '; '.join(partes) or 'sin cambios de red'


def alimentadores_tocados(viejo: Mapping[str, Any], nuevo: Mapping[str, Any], dif: Diferencias) -> dict[str, Any]:
    """Qué alimentadores cambian con el archivo nuevo y cuáles se quedan como estaban (022:RF-104).

    Usuario, 2026-12-03: «si no había ninguna modificación al hacer la comparación de algún alimentador del sistema, ya
    no se toca, se mantiene y continúa con el flujo que le falta, o si está completo hasta con proyecto se mantiene…
    debe evitar hacer doble trabajo». Lo nuevo y lo cambiado se buscan en la red nueva; lo quitado, en la del proyecto.
    Devuelve ``tocados`` (alimentador → total y hasta 10 ejemplos), ``sin_cambios`` y ``sin_alimentador`` (lo que no
    cuelga de ninguno, como las barras de una SET).
    """
    de_nuevo, de_viejo = alimentadores_de(nuevo), alimentadores_de(viejo)
    todos = sorted({f.get('loc_name') for f in _filas(nuevo, 'ElmFeeder') + _filas(viejo, 'ElmFeeder')
                    if f.get('loc_name')})
    motivos: dict[str, list[str]] = {}
    sueltos: list[str] = []

    def anotar(mapa, clase: str, nombre: str, que: str) -> None:
        # 115:RF-3: un nombre repetido viene como «carpeta\nombre»; el recorrido conoce el nombre.
        solo = nombre_y_carpeta(nombre)[0]
        duenos = {solo} if clase == 'ElmFeeder' else (mapa.get((clase, solo)) or set())
        for f in sorted(duenos):
            motivos.setdefault(f, []).append(f'{que} {clase} {nombre}')
        if not duenos:
            sueltos.append(f'{que} {clase} {nombre}')

    for clase, nombres in dif.nuevos.items():
        for n in nombres:
            anotar(de_nuevo, clase, n, 'nuevo')
    pareja = {v: k for k, v in dif.barras.items()}
    solo_demanda: dict[str, int] = {}
    for clase, por_nombre in dif.cambiados.items():
        for n, d in por_nombre.items():
            if clase == 'ElmLod' and set(d) <= SOLO_DEMANDA:
                # La P y la Q de la carga en el archivo: la calibración reparte la medida de cabecera por kVA (041) y
                # no las usa; quedan en la red base («Caso base», 032) sin recalibrar por ellas. En Pisco (2026-12-03)
                # 380 cargas cambiaban solo su Q y marcaban como cambiados 19 de los 22 alimentadores.
                for f in de_nuevo.get((clase, n)) or ():
                    solo_demanda[f] = solo_demanda.get(f, 0) + 1
                continue
            # Las barras cambiadas se nombran como en el proyecto; su pareja en la red nueva dice el alimentador.
            anotar(de_nuevo, clase, pareja.get(n, n) if clase == 'ElmTerm' else n, 'cambiado')
    for clase, nombres in dif.quitados.items():
        for n in nombres:
            anotar(de_viejo, clase, n, 'quitado')
    # Un alimentador que el archivo nuevo ya no trae (SC215 en Pisco) no se recalibra: queda en el proyecto y se dice.
    quitados = sorted(set(dif.quitados.get('ElmFeeder') or ()))
    fichas = {f: {'total': len(m), 'ejemplos': m[:10], 'conteo': _conteo(m)} for f, m in sorted(motivos.items())}
    tocados = {f: v for f, v in fichas.items() if f not in quitados}
    # 022:RF-105: lo que se quitó de un alimentador que el archivo ya no trae (SC215) también se cuenta y se dice.
    # 022:RF-135: cuánta potencia instalada de SED mueve el archivo en cada alimentador, frente a la que tiene.
    for f, kva in kva_de_sed_movidos(viejo, nuevo, dif, de_viejo, de_nuevo).items():
        if f in tocados:
            tocados[f]['kva_sed'] = kva
    return {'tocados': tocados,
            'quitados_del_archivo': {f: v for f, v in fichas.items() if f in quitados},
            'sed_nuevas': sorted(dif.nuevos.get('ElmTr2') or ()),
            'sed_quitadas': sorted(dif.quitados.get('ElmTr2') or ()),
            'alimentadores_quitados': quitados,
            'sin_cambios': [f for f in todos if f not in tocados and f not in quitados],
            'solo_demanda_del_archivo': dict(sorted(solo_demanda.items())),
            'sin_alimentador': sueltos[:50], 'sin_alimentador_total': len(sueltos)}


# La auditoría de la red (``auditoria_red``, 11-12) compara el proyecto de DIgSILENT con el DGS del archivo usando las
# mismas claves, barras y filas que esta actualización: se exponen con nombre público para que no haya dos maneras de
# casar un elemento con otro ni un módulo que lea lo privado de otro (002:RF-1).
Claves = _Claves
barras = _barras
filas = _filas


def kva_de_las_sed(dgs: Mapping[str, Any]) -> dict[str, float]:
    """Los kVA de cada transformador de SED del DGS (``ElmTr2`` → ``TypTr2.strn``, en MVA)."""
    tipos = {r.get('FID'): _numero(r.get('strn')) * 1000.0 for r in _filas(dgs, 'TypTr2')}
    return {r.get('loc_name'): tipos.get(r.get('typ_id'), 0.0) for r in _filas(dgs, 'ElmTr2') if r.get('loc_name')}


def _numero(valor: Any) -> float:
    try:
        x = float(valor)
    except (TypeError, ValueError):
        return 0.0
    return x if math.isfinite(x) else 0.0


def kva_de_sed_movidos(viejo: Mapping[str, Any], nuevo: Mapping[str, Any], dif: 'Diferencias',
                       de_viejo: Mapping[tuple[str, str], set[str]],
                       de_nuevo: Mapping[tuple[str, str], set[str]]) -> dict[str, dict[str, float]]:
    """022:RF-135: por alimentador, los kVA de SED que entran, salen o cambian de tamaño con el archivo nuevo
    (``movidos``) y los que tiene instalados (``total``, en el archivo nuevo)."""
    kva_n, kva_v = kva_de_las_sed(nuevo), kva_de_las_sed(viejo)
    total: dict[str, float] = {}
    movidos: dict[str, float] = {}
    for (clase, nombre), duenos in de_nuevo.items():
        if clase == 'ElmTr2':
            for f in duenos:
                total[f] = total.get(f, 0.0) + kva_n.get(nombre, 0.0)

    def sumar(duenos, kva: float) -> None:
        for f in duenos or ():
            movidos[f] = movidos.get(f, 0.0) + kva

    for n in dif.nuevos.get('ElmTr2') or ():
        sumar(de_nuevo.get(('ElmTr2', n)), kva_n.get(n, 0.0))
    for n in dif.quitados.get('ElmTr2') or ():
        sumar(de_viejo.get(('ElmTr2', n)), kva_v.get(n, 0.0))
    for n in (dif.cambiados.get('ElmTr2') or {}):
        sumar(de_nuevo.get(('ElmTr2', n)), abs(kva_n.get(n, 0.0) - kva_v.get(n, 0.0)))
    return {f: {'movidos': round(movidos.get(f, 0.0), 1), 'total': round(total.get(f, 0.0), 1)}
            for f in sorted(set(movidos) | set(total))}


#: 022:RF-135: la parte de la potencia instalada que el parche debe mover para que el alimentador se recalibre; la
#: misma tolerancia del cuadre (091): con menos, la cabecera sigue cuadrando y recalibrar no cambia nada.
PARTE_QUE_RECALIBRA = 0.01


def recalibrar_por_la_red(tocados: Mapping[str, Any], parte: float = PARTE_QUE_RECALIBRA) -> list[str]:
    """022:RF-135 (usuario, 2026-12-12): tras la actualización por diferencias se recalibran solo los alimentadores
    cuyo parche movió SED que cuentan («siempre cuando se haya hecho parche de muchos transformadores; si no hay
    cambios no debería recalibrar»). Sin SED movidas (tramos, maniobras, trazado), ninguno."""
    out = []
    for f, ficha in (tocados or {}).items():
        kva = (ficha or {}).get('kva_sed') if isinstance(ficha, Mapping) else None
        movidos = float((kva or {}).get('movidos') or 0.0)
        if movidos > 0 and movidos >= parte * max(float((kva or {}).get('total') or 0.0), 1e-9):
            out.append(f)
    return sorted(out)


#: Las casillas de la red de cada fuente, la que fecha la fuente entera (una fuente por vez).
CASILLAS_DE_LA_RED = ('red', 'mdb', 'vnr_package')


def fecha_de_la_fuente(carpeta_ejecucion: Path | str | None) -> float | None:
    """022:RF-136: la fecha de la red de una ejecución, en segundos: la ``DATE=`` de la cabecera ``[GENERAL]`` del TXT y,
    en una fuente sin fecha propia (la base ``.mdb``, el paquete VNR-GIS), la del fichero original. ``None`` si no se
    sabe: entonces no se compara y manda la huella."""
    import json
    import os
    import re
    from datetime import datetime
    from pathlib import Path as _P

    if carpeta_ejecucion is None:
        return None
    carpeta = _P(carpeta_ejecucion)
    try:
        manifiesto = json.loads((carpeta / 'source_manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    for f in manifiesto.get('files') or []:
        if f.get('slot') not in CASILLAS_DE_LA_RED:
            continue
        copia = carpeta / str(f.get('path') or '')
        if f.get('slot') == 'red' and copia.is_file():
            with copia.open('r', encoding='latin-1', errors='replace') as h:
                cabecera = h.read(4096)
            m = re.search(r'^DATE=(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}):(\d{2}))?', cabecera, re.M)
            if m:
                d, mes, a, hh, mm, ss = (int(x) if x else 0 for x in m.groups())
                try:
                    return datetime(a, mes, d, hh, mm, ss).timestamp()
                except ValueError:
                    pass
        original = str(f.get('source_path') or '')
        if original and os.path.isfile(original):
            return os.path.getmtime(original)
    return None


def fuente_mas_reciente(nueva: float | None, anterior: float | None) -> bool:
    """022:RF-136 (usuario, 2026-12-12): «esto es solo cuando se inserta nuevos TXT, MDB o VNR-GIS con fechas más actuales,
    y si es de la misma fecha no se hace nada». Sin una de las dos fechas, no se decide por la fecha."""
    if nueva is None or anterior is None:
        return True
    return nueva > anterior


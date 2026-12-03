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
from typing import Any

from convertersmartgrid.dominio import catalogo_pf

#: Clases que se comparan por su nombre, con los atributos de la red base que cuentan como cambio (115:RF-2: del
#: catálogo de DIgSILENT, no de una lista propia).
POR_NOMBRE: dict[str, tuple[str, ...]] = catalogo_pf.por_nombre()
#: Clases cuyo tipo (``typ_id``) se compara por el nombre del tipo.
CON_TIPO: dict[str, str] = catalogo_pf.con_tipo()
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
    #: 115:RF-3: clase → nombres que el DGS repite (el nombre solo es único en su carpeta); no se comparan.
    repetidos: dict[str, list[str]] = field(default_factory=dict)

    def vacio(self) -> bool:
        return not any(self.nuevos.values()) and not any(self.cambiados.values())

    def a_dict(self) -> dict[str, Any]:
        return {'nuevos': self.nuevos, 'quitados': self.quitados,
                'cambiados': {c: {n: {a: list(v) for a, v in d.items()} for n, d in x.items()}
                              for c, x in self.cambiados.items()},
                'barras': self.barras, 'barras_por_gps': self.barras_por_gps, 'repetidos': self.repetidos}

    def resumen(self) -> str:
        partes = []
        for clase, que in (('ElmFeeder', 'alimentadores'), ('ElmXnet', 'fuentes'), ('ElmTr2', 'SED'),
                           ('ElmLne', 'tramos'), ('ElmCoup', 'seccionadores'), ('ElmTerm', 'barras')):
            n, c, q = (len(self.nuevos.get(clase) or []), len(self.cambiados.get(clase) or {}),
                       len(self.quitados.get(clase) or []))
            if n or c or q:
                partes.append(f'{que}: {n} nuevos, {c} cambiados, {q} quitados')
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


def _barras(dgs: Mapping[str, Any]) -> dict[str, tuple[float | None, float | None, float | None]]:
    return {r['loc_name']: (_num(r.get('GPSlat')), _num(r.get('GPSlon')), _num(r.get('uknom')))
            for r in _filas(dgs, 'ElmTerm') if r.get('loc_name')}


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


def _extremos(dgs: Mapping[str, Any], clase: str) -> dict[str, dict[str, tuple[str, str]]]:
    """De cada elemento de ``clase`` por su nombre: lado (``obj_bus``) → (barra, fases del cubículo ``it2p1,2,3``)."""
    barras = {r.get('FID'): r.get('loc_name') for r in _filas(dgs, 'ElmTerm')}
    elementos = {r.get('FID'): r.get('loc_name') for r in _filas(dgs, clase)}
    out: dict[str, dict[str, tuple[str, str]]] = {}
    for c in _filas(dgs, 'StaCubic'):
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
    out.barras, out.barras_por_gps = emparejar_barras(_barras(viejo), _barras(nuevo))
    out.nuevos['ElmTerm'] = sorted(set(_barras(nuevo)) - set(out.barras))
    out.quitados['ElmTerm'] = sorted(set(_barras(viejo)) - set(out.barras.values()))
    fases_v = {r['loc_name']: r.get('phtech') for r in _filas(viejo, 'ElmTerm') if r.get('loc_name')}
    fases_n = {r['loc_name']: r.get('phtech') for r in _filas(nuevo, 'ElmTerm') if r.get('loc_name')}
    out.cambiados['ElmTerm'] = {v: {'phtech': (fases_v.get(v), fases_n.get(n))} for n, v in sorted(out.barras.items())
                                if not _igual(fases_v.get(v), fases_n.get(n))}
    tipos_v, tipos_n = _tipos(viejo), _tipos(nuevo)
    for clase, atributos in POR_NOMBRE.items():
        # 115:RF-3: un nombre repetido en la clase no se empareja con el primero que aparezca; se dice y no se compara.
        repetidos = sorted(_repetidos(_filas(viejo, clase)) | _repetidos(_filas(nuevo, clase)))
        if repetidos:
            out.repetidos[clase] = repetidos
        a = {r['loc_name']: r for r in _filas(viejo, clase) if r.get('loc_name') and r['loc_name'] not in repetidos}
        b = {r['loc_name']: r for r in _filas(nuevo, clase) if r.get('loc_name') and r['loc_name'] not in repetidos}
        out.nuevos[clase] = sorted(set(b) - set(a))
        out.quitados[clase] = sorted(set(a) - set(b))
        cambios: dict[str, dict[str, tuple[Any, Any]]] = {}
        ext_v, ext_n = _extremos(viejo, clase), _extremos(nuevo, clase)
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
    return out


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
    barras_de: dict[str, list[str]] = {}
    elementos_en: dict[str, list[str]] = {}
    cubiculo: dict[str, tuple[str, str]] = {}
    for c in _filas(dgs, 'StaCubic'):
        barra, elemento = c.get('fold_id'), c.get('obj_id')
        if barra and elemento:
            cubiculo[c['FID']] = (barra, elemento)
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


#: Cómo se nombra cada clase del DGS en el resumen al operador (022:RF-105): singular, plural y si es femenino.
_NOMBRE_CLASE = {'ElmTr2': ('SED', 'SED', True), 'ElmLne': ('tramo', 'tramos', False),
                 'ElmCoup': ('seccionador', 'seccionadores', False), 'ElmTerm': ('barra', 'barras', True),
                 'ElmLod': ('carga', 'cargas', True), 'ElmShnt': ('banco', 'bancos', False),
                 'ElmFeeder': ('alimentador', 'alimentadores', False), 'ElmXnet': ('red externa', 'redes externas', True)}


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
        duenos = {nombre} if clase == 'ElmFeeder' else (mapa.get((clase, nombre)) or set())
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
    return {'tocados': tocados,
            'quitados_del_archivo': {f: v for f, v in fichas.items() if f in quitados},
            'sed_nuevas': sorted(dif.nuevos.get('ElmTr2') or ()),
            'sed_quitadas': sorted(dif.quitados.get('ElmTr2') or ()),
            'alimentadores_quitados': quitados,
            'sin_cambios': [f for f in todos if f not in tocados and f not in quitados],
            'solo_demanda_del_archivo': dict(sorted(solo_demanda.items())),
            'sin_alimentador': sueltos[:50], 'sin_alimentador_total': len(sueltos)}

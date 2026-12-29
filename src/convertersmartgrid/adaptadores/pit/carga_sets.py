"""La carga de cada SET para el F-202 y el F-203, y los alimentadores del F-204, desde la red del estudio, la demanda por
barra del F-120 y las obras del plan (107:RF-354 a RF-363).

Por qué (2026-12-28): los tres salían en blanco. El estudio ya tenía cada transformador con sus barras, la demanda no
coincidente de cada barra y el año de cada obra, pero nadie los juntaba: ``planeamiento.cargabilidad_no_coincidente`` reparte
la demanda de la SET entre todos sus transformadores por potencia, y en una SET con dos tensiones eso carga al devanado de
10 kV con la demanda del de 22,9 kV. Aquí cada devanado lleva la de su propia barra.

No se supone nada: la demanda que pasa a la barra de 60 kV no está en el F-120 y su celda queda vacía con su motivo; una barra
del F-120 sin transformador en la red se nombra; un transformador elevador de una central no es de una SET de demanda.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ...dominio.pit import PitError
from ...dominio.pit.capacidad_set import MT_MAX_KV, palabras_de_set
from ...dominio.registro_normativo import RegistroNormativo
from .planeamiento import alimentadores_mt, cita

__all__ = ['alimentadores_declarados', 'carga_de_las_sets', 'criterio_no_coincidente', 'sobrecargas_no_coincidentes',
           'transformadores_excedidos']

_LADOS = {'trafo2': (('hv', 'sn_mva'), ('lv', 'sn_mva')),
          'trafo3': (('hv', 'sn_hv_mva'), ('mv', 'sn_mv_mva'), ('lv', 'sn_lv_mva'))}
#: Desde esta tensión el primario es de muy alta: la misma separación que usa el F-209.
_MAT_KV = 138.0


class _Nudos:
    """Las barras que un acoplamiento cerrado une son una sola: comparten su demanda y sus transformadores."""

    def __init__(self, uniones: Iterable[Mapping[str, Any]]):
        self.padre: dict[str, str] = {}
        for u in uniones:
            if u.get('cerrado'):
                a, b = self.de(u['desde']), self.de(u['hasta'])
                if a != b:
                    self.padre[max(a, b)] = min(a, b)

    def de(self, barra: Any) -> str:
        b = str(barra)
        while self.padre.get(b, b) != b:
            b = self.padre[b]
        return b


def _es_la_barra(b: Mapping[str, Any], fila: Mapping[str, Any]) -> bool:
    nombre = str(fila.get('barra') or '').strip().upper()
    if not nombre:
        return False
    propios = {str(b.get(k) or '').strip().upper() for k in ('barra_f121', 'nombre', 'id')}
    return nombre in propios or f'{b.get("set") or ""} '.upper().startswith(f'{fila.get("set")} {nombre} '.upper())


def _cifra(v: float) -> str:
    return f'{round(float(v), 2):g}'.replace('.', ',')


def _del_programa(red: Any, cambios: Iterable[Mapping[str, Any]], anio_0: int
                  ) -> tuple[list[dict[str, Any]], dict[str, dict], list[Mapping[str, Any]], list[dict[str, Any]]]:
    """Los transformadores y los traslados de carga con el año relativo en que entran y salen, todas las barras y todos los
    acoplamientos."""
    trafos = [{**t, 'tipo': tipo, '_entra': None, '_sale': None} for tipo in _LADOS for t in red.de_tipo(tipo)]
    traslados = [{**t, '_entra': None, '_sale': None} for t in red.de_tipo('traslado')]
    por_id = {str(t['id']): t for t in [*trafos, *traslados]}
    barras = {str(b['id']): dict(b) for b in red.de_tipo('barra')}
    uniones = list(red.de_tipo('union'))
    for c in sorted((c for c in cambios if c.get('accion') in ('alta', 'baja')), key=lambda c: int(c['anio'])):
        e, anio = c['elemento'], int(c['anio']) - anio_0
        if c['accion'] == 'baja':
            t = por_id.get(str(e.get('id') if isinstance(e, Mapping) else e))
            if t is not None:
                t['_sale'] = anio
        elif e.get('tipo') in _LADOS or e.get('tipo') == 'traslado':
            t = {**e, '_entra': anio, '_sale': None}
            (trafos if e['tipo'] in _LADOS else traslados).append(t)
            por_id[str(e['id'])] = t
        elif e.get('tipo') == 'barra':
            barras.setdefault(str(e['id']), dict(e))
        elif e.get('tipo') == 'union':
            uniones.append(e)
    return trafos, barras, uniones, traslados


def _sets(trafos: Sequence[Mapping[str, Any]], barras: Mapping[str, Mapping[str, Any]], nudos: _Nudos,
          de_la_demanda: Mapping[str, str]) -> dict[str, str]:
    """Transformador → SET: la de sus barras en el F-120; si no la tienen, la que nombran, la del transformador con el que
    comparte barra o, sin ninguna, el nombre de su barra sin la tensión."""
    conocidas = {s: palabras_de_set(s) for s in de_la_demanda.values()}
    salida: dict[str, str] = {}
    por_nudo: dict[str, str] = {}

    def lados(t: Mapping[str, Any]) -> list[str]:
        return [str(t[k]) for k, _ in reversed(_LADOS[t['tipo']]) if t.get(k)]

    def anotar(t: Mapping[str, Any], s: str) -> None:
        salida[str(t['id'])] = s
        for b in lados(t):
            por_nudo.setdefault(nudos.de(b), s)

    def nombrada(b: str) -> str | None:
        fila = barras.get(b) or {}
        if fila.get('set'):
            return next((s for s in conocidas if f'{fila["set"]} '.upper().startswith(f'{s} '.upper())), str(fila['set']))
        suyas = palabras_de_set(fila.get('nombre'))
        return max((s for s, w in conocidas.items() if w and w <= suyas), key=lambda s: len(conocidas[s]), default=None)

    for busca in (lambda b: de_la_demanda.get(nudos.de(b)), nombrada, lambda b: por_nudo.get(nudos.de(b))):
        for t in trafos:
            if str(t['id']) not in salida:
                s = next((x for x in map(busca, lados(t)) if x), None)
                if s:
                    anotar(t, s)
    for t in trafos:
        if str(t['id']) not in salida:
            textos = [re.sub(r'[\s\d.,]*\d[A-Z]?$', '', str((barras.get(b) or {}).get('nombre') or b)).strip()
                      for b in lados(t)]
            anotar(t, next((x for x in textos if x), str(t.get('nombre') or t['id'])))
    return salida


def carga_de_las_sets(registro: RegistroNormativo, red: Any, demanda: Sequence[Mapping[str, Any]], *, anio_0: int,
                      cambios: Iterable[Mapping[str, Any]] = (), fecha: str | None = None) -> dict[str, Any]:
    """La entrada de ``formatos_obras`` para el F-202 (la red con lo ya aprobado) o el F-203 (además, las obras del plan):
    ``cargabilidad``, ``niveles``, ``sistemas`` y ``comentarios``, con los ``avisos`` de lo que no se pudo.

    ``demanda``: las filas del F-120 (``set``, ``barra``, ``sistema`` y ``potencia_mw`` desde ``anio_0``). La de una barra se
    reparte entre los devanados que la alimentan por su potencia, cada año con los que están en servicio; la del primario es la
    suma de la de sus secundarios de media tensión. Un traslado pasa su fracción de la barra que descarga a la que la toma, como
    en el flujo (``red_pandapower.con_traslados``)."""
    cita(registro, 'pit.norma_tarifas.11.5', fecha)
    fp = float(cita(registro, 'pit.factor_potencia_barras_mt', fecha)['valor'])
    cambios = list(cambios)
    trafos, barras, uniones, traslados = _del_programa(red, cambios, anio_0)
    nudos = _Nudos(uniones)
    anios = range(max((len(f.get('potencia_mw') or ()) for f in demanda), default=0))
    avisos: list[str] = []

    # Los elevadores (todos sus secundarios en barras de máquinas) y los de media a media no son de una SET de demanda.
    con_fila = {nudos.de(i) for i, b in barras.items() if any(_es_la_barra(b, f) for f in demanda)}
    maquinas = {nudos.de(m['barra']) for m in red.de_tipo('maquina_cc') if m.get('barra')} - con_fila
    propios = []
    for t in trafos:
        secundarios = [nudos.de(t[k]) for k, _ in _LADOS[t['tipo']][1:] if t.get(k)]
        kv = (barras.get(str(t['hv'])) or {}).get('kv') or t.get('vn_hv_kv') or 0
        if float(kv) <= MT_MAX_KV or (secundarios and all(s in maquinas for s in secundarios)):
            avisos.append(f'{t.get("nombre") or t["id"]}: elevador de una central o de media a media tensión, no es de una SET')
        else:
            propios.append(t)

    def en_servicio(t: Mapping[str, Any], a: int) -> bool:
        return (t['_entra'] is None or a >= t['_entra']) and (t['_sale'] is None or a < t['_sale'])

    # Cada devanado de media, con el nudo que alimenta.
    por_nudo: dict[str, list[tuple[Mapping[str, Any], str, float]]] = {}
    for t in propios:
        for k, sn in _LADOS[t['tipo']][1:]:
            b = barras.get(str(t.get(k))) or {}
            if b and float(b.get('kv') or t.get(f'vn_{k}_kv') or 0) <= MT_MAX_KV:
                por_nudo.setdefault(nudos.de(t[k]), []).append((t, k, float(t[sn])))
    # La demanda de cada nudo (MW): la de su fila o, si la fila es de varios, su parte por la potencia que lo alimenta.
    de_nudo: dict[str, dict[int, float]] = {}
    series: dict[tuple[str, str], dict[int, float]] = {}
    de_la_demanda: dict[str, str] = {}
    sistemas: dict[str, Any] = {}
    for f in demanda:
        suyos = sorted({nudos.de(i) for i, b in barras.items() if _es_la_barra(b, f)})
        for n in suyos:
            de_la_demanda.setdefault(n, str(f['set']))
        sistemas.setdefault(str(f['set']), f.get('sistema'))
        if not any(n in por_nudo for n in suyos):
            avisos.append(f'{f["set"]}, barra {f["barra"]}: su demanda no pasa por un devanado de media tensión de la red'
                          + ('' if suyos else ' (la barra no está en la red)'))
            continue
        for a, mw in enumerate(f.get('potencia_mw') or ()):
            potencia = {n: sum(sn for t, _, sn in por_nudo.get(n, ()) if en_servicio(t, a)) for n in suyos}
            total = sum(potencia.values())
            if mw is None or not total:
                continue
            for n, mva in potencia.items():
                if mva:
                    de_nudo.setdefault(n, {})[a] = de_nudo.get(n, {}).get(a, 0.0) + float(mw) * mva / total
    antes = {n: dict(s) for n, s in de_nudo.items()}
    pasan: dict[str, list[str]] = {}
    for t in traslados:
        desde, hasta, f = nudos.de(t['desde']), nudos.de(t['hasta']), float(t['fraccion'])
        if hasta not in por_nudo:
            avisos.append(f'{t.get("nombre") or t["id"]}: la barra que toma la carga no tiene transformador en la red; no se traslada')
            continue
        movidos = [a for a in antes.get(desde, {}) if en_servicio(t, a)]
        for a in movidos:
            mw = antes[desde][a] * f
            de_nudo[desde][a] -= mw
            de_nudo.setdefault(hasta, {})[a] = de_nudo.get(hasta, {}).get(a, 0.0) + mw
        if movidos:
            for n in (desde, hasta):
                pasan.setdefault(n, []).append(f'{t.get("nombre") or t["id"]}: {_cifra(100 * f)} % desde {anio_0 + min(movidos)}')
    for n, serie in de_nudo.items():
        for a, mw in serie.items():
            vivos = [(t, k, sn) for t, k, sn in por_nudo.get(n, ()) if en_servicio(t, a)]
            total = sum(sn for _, _, sn in vivos)
            for t, k, sn in vivos:
                s = series.setdefault((str(t['id']), k), {})
                s[a] = s.get(a, 0.0) + mw / fp * sn / total

    set_de = _sets(propios, barras, nudos, de_la_demanda)
    niveles_de: dict[str, set[str]] = {}
    nivel: dict[str, str] = {}
    for t in propios:
        kv = float((barras.get(str(t['hv'])) or {}).get('kv') or t.get('vn_hv_kv') or 0)
        nivel[str(t['id'])] = 'MAT/AT' if kv >= _MAT_KV else 'AT/MT'
        niveles_de.setdefault(set_de[str(t['id'])], set()).add(nivel[str(t['id'])])

    orden = {s: i for i, s in enumerate(dict.fromkeys(str(f['set']) for f in demanda))}
    filas: list[dict[str, Any]] = []
    niveles: dict[str, str] = {}
    comentarios: dict[str, list[str]] = {}
    nombres: dict[tuple[str, str], int] = {}
    for t in sorted(propios, key=lambda t: orden.get(set_de[str(t['id'])], len(orden))):
        tid, s = str(t['id']), set_de[str(t['id'])]
        # Una SET con los dos niveles tiene una sección en cada grupo del formato.
        rotulo = f'{s} ({nivel[tid]})' if len(niveles_de[s]) > 1 else s
        niveles[rotulo] = nivel[tid]
        sistemas.setdefault(rotulo, sistemas.get(s))
        lados = [(k, float(t[sn])) for k, sn in _LADOS[t['tipo']] if t.get(k)]
        potencia = '/'.join(_cifra(sn) for _, sn in (lados if t['tipo'] == 'trafo3' else lados[:1]))
        nombre = f'{t.get("nombre") or tid} {potencia} MVA'
        nombres[(rotulo, nombre)] = n = nombres.get((rotulo, nombre), 0) + 1
        nombre += f' n.º {n}' if n > 1 else ''
        if t['_entra'] is not None:
            comentarios.setdefault(rotulo, []).append(f'entra {nombre} en {anio_0 + t["_entra"]}')
        if t['_sale'] is not None:
            comentarios.setdefault(rotulo, []).append(f'sale {nombre} en {anio_0 + t["_sale"]}')
        for n in dict.fromkeys(nudos.de(t[k]) for k, _ in lados):
            comentarios.setdefault(rotulo, []).extend(x for x in pasan.get(n, ()) if x not in comentarios.get(rotulo, ()))
        media = [k for k, _ in lados[1:] if (tid, k) in series]
        de_alta = [k for k, _ in lados[1:]
                   if float((barras.get(str(t[k])) or {}).get('kv') or t.get(f'vn_{k}_kv') or 0) > MT_MAX_KV]
        primario = {} if de_alta else {a: sum(series[(tid, k)].get(a, 0.0) for k in media)
                                       for a in sorted({a for k in media for a in series[(tid, k)]})}
        for k, sn in lados:
            motivo = ('el F-120 no trae la demanda que pasa a la red de alta tensión' if k in de_alta or (k == 'hv' and de_alta)
                      else 'el F-120 no trae demanda en la barra de este devanado')
            dem = primario if k == 'hv' else series.get((tid, k), {})
            filas.append({'id': tid, 'set': rotulo, 'trafo': nombre, 'devanado': k, 'capacidad_mva': sn,
                          'kv': (barras.get(str(t[k])) or {}).get('kv') or t.get(f'vn_{k}_kv'),
                          'anio_fabricacion': t.get('anio_fabricacion'), 'demanda_mva': dem,
                          'capacidad_por_anio': {a: sn for a in anios if en_servicio(t, a)},
                          'motivo': None if dem else motivo,
                          'anio_supera': next((a for a in sorted(dem) if dem[a] > sn), None)})
    return {'cargabilidad': filas, 'niveles': niveles, 'sistemas': {s: sistemas.get(s) for s in niveles},
            'comentarios': {s: '; '.join(x) for s, x in comentarios.items() if x}, 'avisos': avisos}


def transformadores_excedidos(registro: RegistroNormativo, cargabilidad: Iterable[Mapping[str, Any]], anio_0: int,
                              hasta: int, fecha: str | None = None) -> list[dict[str, Any]]:
    """107:RF-361 (num. 11.5 y 12.1.6): los transformadores que, con las obras del plan, pasan del factor de utilización máximo
    con la demanda no coincidente en los años 1 a ``hasta``: su SET, los años y el mayor factor de sus devanados."""
    fu = float(cita(registro, 'pit.factor_utilizacion_max', fecha)['valor'])
    por_trafo: dict[tuple[str, str], dict[int, float]] = {}
    for f in cargabilidad:
        for a, mva in f['demanda_mva'].items():
            uso = mva / float(f['capacidad_mva'])
            if 1 <= a <= hasta and uso > fu + 1e-9:
                usos = por_trafo.setdefault((str(f['set']), str(f['trafo'])), {})
                usos[a] = max(usos.get(a, 0.0), uso)
    return [{'set': s, 'trafo': t, 'anios': [anio_0 + a for a in sorted(u)], 'factor': max(u.values())}
            for (s, t), u in por_trafo.items()]


def criterio_no_coincidente(registro: RegistroNormativo, demanda: Sequence[Mapping[str, Any]], anio_0: int,
                            fecha: str | None = None) -> dict[str, Any]:
    """107:RF-363: lo que el estudio necesita para juzgar los transformadores con el F-120 en cada red y cada año; va dentro de los
    límites (``no_coincidente``) porque todo lo que decide si una red cumple ya los recibe, también en otro proceso."""
    regla = cita(registro, 'pit.factor_utilizacion_max', fecha)
    return {'demanda': [dict(f) for f in demanda], 'anio_0': int(anio_0), 'limite_pct': 100 * float(regla['valor']),
            'fecha': fecha}


def sobrecargas_no_coincidentes(registro: RegistroNormativo, red: Any, criterio: Mapping[str, Any] | None, anio: int
                                ) -> list[dict[str, Any]]:
    """107:RF-363: las violaciones de carga de los transformadores de ``red`` con la demanda no coincidente de ``anio``, con la
    forma de las del diagnóstico: el devanado más cargado de cada uno. Un año fuera del F-120 no se extrapola."""
    if not criterio:
        return []
    k = int(anio) - criterio['anio_0']
    filas = [{**f, 'potencia_mw': [f['potencia_mw'][k]]} for f in criterio['demanda']
             if 0 <= k < len(f.get('potencia_mw') or ())]
    if not filas:
        return []
    peor: dict[str, float] = {}
    for f in carga_de_las_sets(registro, red, filas, anio_0=anio, fecha=criterio.get('fecha'))['cargabilidad']:
        for mva in f['demanda_mva'].values():
            peor[f['id']] = max(peor.get(f['id'], 0.0), 100 * mva / float(f['capacidad_mva']))
    limite = criterio['limite_pct']
    return [{'elemento': i, 'magnitud': 'cargabilidad_pct', 'valor': v, 'limite': limite, 'completo': True,
             'demanda': 'no_coincidente'} for i, v in sorted(peor.items()) if v > limite + 1e-7]


def alimentadores_declarados(registro: RegistroNormativo, demanda: Sequence[Mapping[str, Any]],
                             declarados: Iterable[Mapping[str, Any]], fecha: str | None = None) -> dict[str, Any]:
    """La entrada del F-204: por SET y tensión, los alimentadores que pide su demanda del F-120 con la capacidad por alimentador
    y los existentes que el área declara (``set``, ``kv``, ``capacidad_mw``, ``existentes``). Una SET sin declarar se nombra."""
    dichos: dict[tuple[str, float], Mapping[str, Any]] = {}
    for d in declarados:
        faltan = [k for k in ('set', 'kv', 'capacidad_mw', 'existentes') if d.get(k) in (None, '')]
        if faltan:
            raise PitError(f'alimentadores: a la SET {d.get("set")!r} le falta {", ".join(faltan)}')
        dichos[(str(d['set']).strip().upper(), float(d['kv']))] = d
    series: dict[tuple[str, float], dict[int, float]] = {}
    sistemas: dict[str, Any] = {}
    for f in demanda:
        kv = f.get('tension_kv')
        if not isinstance(kv, (int, float)) or kv > MT_MAX_KV:
            continue
        s = series.setdefault((str(f['set']), float(kv)), {})
        sistemas.setdefault(str(f['set']), f.get('sistema'))
        for a, mw in enumerate(f.get('potencia_mw') or ()):
            if mw is not None:
                s[a] = s.get(a, 0.0) + float(mw)
    filas = []
    for (nombre, kv), serie in series.items():
        d = dichos.pop((nombre.strip().upper(), kv), None)
        if d is None:
            filas.append({'set': nombre, 'kv': kv, 'motivo': f'el área no declara sus alimentadores a {kv:g} kV ni su capacidad'})
            continue
        calculada = alimentadores_mt(registro, {nombre: serie}, {nombre: float(d['capacidad_mw'])},
                                     {nombre: int(d['existentes'])}, fecha)[0]
        filas.append({**calculada, 'kv': kv})
    if dichos:
        raise PitError('alimentadores: el F-120 no trae ' + ', '.join(f'{s} a {kv:g} kV' for s, kv in sorted(dichos)))
    return {'alimentadores': filas, 'sistemas': sistemas}

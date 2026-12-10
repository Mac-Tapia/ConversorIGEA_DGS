"""Estudio VNR de una empresa desde su inventario VNR-GIS (modelo canónico del módulo ``vnr``), con la Guía del VNR
(RCD 232-2017-OS/CD; spec 108, RF-21 a RF-25).

Cada tramo del inventario lleva en ``conductor_code`` su código VNR del Anexo 2 y la letra de tensión de la Tabla 9 del
Anexo 3 (p. ej. «AA05003D»): de la descripción del Anexo 2 salen su material, su sección y sus conductores. Las SED son
los transformadores del modelo, con la máxima demanda de las cargas de su nodo. El estudio zonifica (art. 22), reparte
cada tramo por las zonas que cruza, adapta (arts. 23 a 44), codifica y valoriza (art. 17.2). Lo que falta para una regla
(una SED sin demanda, un código que el Anexo 2 no tiene) queda como hueco nombrado: nunca se inventa.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace

from ...dominio.registro_normativo import RegistroNormativo
from ...aplicacion.vad.vnr_guia import (EQUIPO_POR_PREFIJO, RAICES_ANEXO2, ItemMetrado, ResultadoVnr, SedZonificable, Tramo,
                       TramoAdaptado, VnrGuiaError, Zonificacion, adaptar_equipo, adaptar_red_bt, adaptar_red_mt,
                       adaptar_sed, calcular_vnr, codigo_de_equipo, codigo_de_sed, items_de_red, kva_adaptado,
                       porciones_por_zona, zonificar)
from ...dominio.util import cuenta as _cuenta

POSTES = {'urbano_alta': 'C', 'urbano_media_baja': 'C', 'urbano_rural': 'C', 'rural_ser': 'A'}  # Tabla 11: C/A
_FORMA = re.compile(r'(?<![\d,])(\d)(?:-1)?x(\d+(?:,\d+)?) mm2')


@dataclass(frozen=True)
class Instalacion:
    nivel: str
    subterranea: bool
    material: str
    seccion_mm2: float
    conductores: int


def instalacion_de_codigo(anexo2: Mapping, codigo: str) -> Instalacion:
    """Material, sección y conductores de un código VNR de red, por su descripción en el Anexo 2."""
    for c in anexo2['codigos']:
        if c['codigo'] != codigo:
            continue
        nivel = {'1': 'MT', '3': 'BT'}.get(c['grupo'].split()[0])
        if nivel is None:
            break
        for subterranea in (False, True):
            sub, raices = RAICES_ANEXO2[(nivel, subterranea)]
            if not c['subcomponente'].startswith(sub.strip()[:2]):
                continue
            # 108:RF-72: el autoportante de servicio particular con alumbrado («SP+AP AUTOPORTANTE DE AL 3x70 mm2 +
            # 1x16 mm2», AS070116) es la red SP de su material y su sección: el expediente de prueba trae así casi toda su
            # red BT y el estudio la dejaba sin adaptar. Las fases son las del SP (la primera forma de la descripción).
            descripcion = c['descripcion'].replace('SP+AP ', 'SP ')
            for material, raiz in sorted(raices.items(), key=lambda kv: -len(kv[1])):
                m = _FORMA.search(descripcion)
                if raiz in descripcion and m:
                    return Instalacion(nivel, subterranea, material, float(m.group(2).replace(',', '.')),
                                       int(m.group(1)))
        break
    raise VnrGuiaError(f'{codigo}: no es un código de red del Anexo 2 que el estudio sepa leer')


#: 108:RF-154: el conductor desnudo de la red aérea MT del Anexo 2 y su par en la red aérea BT (A1.1 «SP COND. DESNUDO DE
#: AL O SIMIL.» / «DE CU»), el origen de la Tabla 7 del Anexo 6. «AA o símil» (aleación de aluminio) y «AL o símil» son
#: el mismo conductor desnudo de aluminio con el nombre de cada nivel.
_DESNUDO_BT = {'aa desnudo': 'al desnudo', 'cu desnudo': 'cu desnudo'}
_LETRAS_BT = frozenset('XYZ')


def instalacion_en_su_red(inst: Instalacion, *, de_la_red_bt: bool, letra: str) -> tuple[Instalacion, str]:
    """108:RF-154: el nivel de un tramo lo dan su red y su letra de tensión, no la familia de su código. Un tramo de la
    red de BT (art. 6.3 de la Guía: los tramos de BT) con letra de BT (Tabla 9 del Anexo 3: X, Y o Z) que declara un
    conductor desnudo con el código de la red aérea MT es un tramo BT desnudo, y se adapta con la Tabla 7 del Anexo 6.
    Devuelve la instalación y la nota; sin cambio, la misma y ``''``.

    Caso real (2026-12-09): 96 tramos BT del expediente de prueba con AA01603 a AA12003 y letra X, Y o Z se adaptaban
    como MT con letra de BT, una clave que el SICODI no tiene."""
    if not de_la_red_bt or letra not in _LETRAS_BT or inst.nivel != 'MT' or inst.subterranea \
            or inst.material not in _DESNUDO_BT:
        return inst, ''
    bt = replace(inst, nivel='BT', material=_DESNUDO_BT[inst.material])
    return bt, (f'tramo de la red BT (Guía, art. 6.3) con letra {letra} (Anexo 3, Tabla 9) y conductor {inst.material} '
                f'del código MT: se adapta como BT {bt.material} (Anexo 6, Tabla 7)')


def _del_anexo2(anexo2: Mapping, codigo: str) -> dict | None:
    """108:RF-72: un código que el Anexo 2 trae pero sin material y sección que adaptar (el neutro subterráneo
    «RED SUBTERRÁNEA - NEUTRO N2SXY 1x35 mm2», N203506, del espacio de prueba): se valoriza con su código."""
    for c in anexo2['codigos']:
        if c['codigo'] == codigo:
            sub = c['subcomponente']
            return {'descripcion': c['descripcion'], 'subfamilia': sub.split(' ', 1)[1] if ' ' in sub else sub}
    return None


def letra_de_tension(anexo2: Mapping, kv: float | None, *, baja: bool = False) -> str | None:
    """La letra de la Tabla 9 del Anexo 3 para una tensión nominal en kV: MT por su valor (10 kV → D); BT por la tensión
    entre fases (0,22 → X, 0,38 → Y «380/220 V», 0,44 → Z «440/220 V»)."""
    if kv is None:
        return None
    for letra, texto in anexo2['tensiones'].items():
        valor = texto.split('/')[0].replace(',', '.').replace(' kV', '').replace(' V', '')
        en_kv = float(valor) / (1000.0 if texto.endswith(' V') else 1.0)
        if texto.endswith(' V') == baja and abs(en_kv - kv) < 1e-6 + 0.005 * kv:
            return letra
    return None


@dataclass
class EstudioVnr:
    zonas_mt: dict[str, int]
    zonas_bt: dict[str, int]
    adaptados_mt: list[TramoAdaptado]
    adaptados_bt: list[TramoAdaptado]
    seds: list[dict]
    resultado: ResultadoVnr
    huecos: list[str] = field(default_factory=list)
    equipos: list[dict] = field(default_factory=list)
    #: 108:RF-65: la partida de cada instalación (porción de tramo por su id y su zona, SED por su id), para el art. 18.
    partidas: dict[str, ItemMetrado] = field(default_factory=dict)
    #: 108:RF-86: los mapas de densidad de MT y de BT con que se adaptó (cada cuadrícula con sus SED).
    mapa_mt: Zonificacion | None = None
    mapa_bt: Zonificacion | None = None
    #: 108:RF-115 a RF-119: los criterios que cambiaron el metrado, con cuántas instalaciones y su cita.
    criterios: list[str] = field(default_factory=list)
    #: 108:RF-121: las tablas N° 44 a 52 del Anexo 4, num. 4 (instalaciones adaptadas), cada una con sus filas.
    anexo4: dict[str, list[dict]] = field(default_factory=dict)


def estudio_vnr(modelo, *, sector: str, sector_sicodi: str, tabla_costos, registro: RegistroNormativo,
                anexo2: Mapping, anexo6: Mapping, corrosivo: Callable[[float, float], bool] | None = None,
                fecha: str | None = None, conservar: Mapping[str, Mapping] | None = None,
                adicionales: Iterable[ItemMetrado] = (),
                zonificacion: tuple[Zonificacion, Zonificacion] | None = None,
                info_sed: Mapping[str, Mapping] | None = None,
                especial: Callable[[float, float], str] | None = None) -> EstudioVnr:
    """El VNR adaptado de ``modelo`` (CanonicalModel). ``corrosivo(x, y)`` dice si un punto está en ambiente corrosivo
    (franja costera; ver ``vnr_guia.es_corrosivo``); sin él, todo es no corrosivo y queda dicho en los huecos.

    108:RF-72, RF-74 (expediente VNR-GIS completo): ``conservar`` son los códigos de tramo que la base de parámetros del
    expediente reconoce ({código: {subfamilia, descripcion}}): si el Anexo 2 no da material y sección que adaptar, el
    tramo se valoriza con su código en vez de quedar sin VNR. ``adicionales`` son las demás partidas del expediente
    (estructuras, equipos, alumbrado, suministros), que entran en el mismo cálculo.

    108:RF-83, RF-86: ``zonificacion`` son los mapas de MT y de BT ya hechos con todas las SED del área de concesión
    (de todos los sistemas y de terceros): al estudiar un sistema, su densidad no se mide solo con sus SED.

    108:RF-114, RF-115, RF-120: ``info_sed`` da de cada SED su tipo y sus fases existentes, si es subterránea y el
    origen de su máxima demanda; ``especial(x, y)`` dice si el punto está en zona histórica o en calle angosta. Las SED
    se adaptan antes que la BT: cada tramo BT sigue el tipo adaptado de su SED (art. 26.1.3), y la BT adaptada va a la
    tensión de la regla de su sector (art. 26.4)."""
    from ...aplicacion.vad.vnr_adaptacion import (TENSIONES_DEL_ANEXO_6, codigo_de_zona, letra_de_postes,
                                                  seccion_a_potencia_constante, tension_adaptada, texto_kv)
    huecos: list[str] = []
    criterios: list[str] = []
    especial = especial or (lambda x, y: '')  # noqa: E731
    postes = {nivel: letra_de_postes(registro, sector, nivel, anexo2, fecha=fecha)[0] for nivel in ('MT', 'BT')}
    conservar = conservar or {}
    if corrosivo is None:
        huecos.append('sin la franja costera del ambiente corrosivo: todos los tramos se adaptan como no corrosivos '
                      '(art. 22.1); declare «vnr.franja_costera» (línea de costa) en el perfil de la empresa')
        corrosivo = lambda x, y: False  # noqa: E731
    nodos = {n.node_id: n for n in modelo.nodes}
    md_por_nodo: dict[str, float] = {}
    for c in modelo.loads:
        md_por_nodo[c.connection_node] = md_por_nodo.get(c.connection_node, 0.0) + float(c.kw or 0.0)
    seds_z, seds_info = [], []
    for t in modelo.transformers:
        n = nodos.get(t.connection_node)
        md = md_por_nodo.get(t.connection_node)
        if n is None or n.x is None or n.y is None:
            huecos.append(f'SED {t.transformer_id}: sin coordenadas; no entra en la zonificación')
            continue
        seds_z.append(SedZonificable(t.transformer_id, n.x, n.y, md or 0.0))
        seds_info.append((t, n, md))
    if zonificacion is None:
        z_mt = zonificar(seds_z, registro, mapa='MT', fecha=fecha)
        z_bt = zonificar(seds_z, registro, mapa='BT', fecha=fecha)
    else:
        z_mt, z_bt = zonificacion
    anexo4: dict[str, list[dict]] = {f'tabla_{n}': [] for n in range(44, 53)}

    def zona_t30(zona: str, corr: bool) -> str:
        try:
            return codigo_de_zona(zona, corr, sector, anexo2)
        except VnrGuiaError:
            return ''

    # 108:RF-115: las SED primero, para que cada tramo BT siga el tipo adaptado de su SED (art. 26.1.3).
    seds, items_sed, tipo_por_sed = [], [], {}
    for t, n, md in seds_info:
        if md is None or md <= 0:
            huecos.append(f'SED {t.transformer_id}: sin máxima demanda de sus cargas; su kVA adaptado no se calcula')
            continue
        kva = kva_adaptado(md, sector, registro, fecha=fecha)
        zona = z_mt.zona_en(n.x, n.y)
        info = (info_sed or {}).get(t.transformer_id) or {}
        tipo_ex = str(info.get('tipo') or 'Todas')                                          # 108:RF-114
        fases = info.get('fases') or (1 if (n.phases and len(n.phases) == 1) else 3)
        esp = especial(n.x, n.y)                                                            # 108:RF-120
        try:
            tipo, cita = adaptar_sed(tipo_ex, kva, fases, zona, sector, registro,
                                     instalada_subterranea=bool(info.get('subterranea')), especial=esp, fecha=fecha)
            codigo, kva_cat = codigo_de_sed(anexo2, tipo, kva)
        except VnrGuiaError as exc:
            huecos.append(f'SED {t.transformer_id}: {exc}')
            continue
        letra, bt = letra_de_tension(anexo2, t.hv_kv), letra_de_tension(anexo2, t.lv_kv, baja=True)
        if letra is None or bt is None:
            huecos.append(f'SED {t.transformer_id}: tensión {t.hv_kv} kV / {t.lv_kv} kV sin código en la Tabla 9 del '
                          'Anexo 3; no se valoriza')
            continue
        tipo_por_sed[t.transformer_id] = tipo
        seds.append({'sed': t.transformer_id, 'md_kw': md, 'kva_adaptado': kva, 'zona': zona, 'tipo': tipo,
                     'codigo': codigo, 'kva_catalogo': kva_cat, 'regla': cita, 'tipo_existente': tipo_ex,
                     'fases': fases, 'md_origen': str(info.get('md_origen') or ''), 'especial': esp})
        items_sed.append(ItemMetrado(codigo, 1, letra, bt, f'SED {t.transformer_id}'))
        anexo4['tabla_46'].append({'sed': t.transformer_id, 'tension_1': letra, 'tension_2': bt,
                                   'zona': zona_t30(zona, corrosivo(n.x, n.y))})
    tramos = {'MT': [], 'BT': []}
    conservados: list[ItemMetrado] = []
    partidas: dict[str, ItemMetrado] = {}
    notas_mt: dict[str, str] = {}
    cambios_mt: dict[tuple, list] = {}
    # 108:RF-23: VNR-GIS deja la baja tensión aparte (``sections_bt``, por SED): entra igual que la MT, con su SED.
    de_bt = {id(s) for s in getattr(modelo, 'sections_bt', [])}
    pasan_a_bt: list[str] = []
    for s in [*modelo.sections, *getattr(modelo, 'sections_bt', [])]:
        codigo, letra = (s.conductor_code[:-1], s.conductor_code[-1:]) if s.conductor_code else ('', '')
        try:
            inst = instalacion_de_codigo(anexo2, codigo)
            inst, nota_red = instalacion_en_su_red(inst, de_la_red_bt=id(s) in de_bt, letra=letra)   # 108:RF-154
            if nota_red:
                pasan_a_bt.append(nota_red)
        except VnrGuiaError as exc:
            info = conservar.get(codigo) or _del_anexo2(anexo2, codigo)
            if info:
                it = ItemMetrado(codigo, float(s.length_m or 0.0) / 1000.0, letra,
                                 'X' if s.overhead is False else POSTES[sector],
                                 f'tramo {s.section_id}: se conserva con su código ({info.get("descripcion") or codigo});'
                                 f' {exc}', info.get('subfamilia', ''))
                conservados.append(it)
                partidas[s.section_id] = it
                continue
            huecos.append(f'tramo {s.section_id}: {exc}')
            continue
        puntos = [tuple(p) for p in (s.geometry or [])]
        zonas = z_mt if inst.nivel == 'MT' else z_bt
        partes = porciones_por_zona(puntos, zonas) if len(puntos) >= 2 else {'Baja': float(s.length_m or 0.0)}
        x, y = puntos[len(puntos) // 2] if puntos else (0.0, 0.0)
        sed = getattr(s, 'sed_id', '') or s.feeder_id
        esp = especial(x, y) if puntos else ''
        kv, seccion, nota = getattr(s, 'nominal_kv', None), inst.seccion_mm2, ''
        if inst.nivel == 'MT':
            # 108:RF-146 (art. 23.1): la MT va a una tensión que su sector admite; 13,2 kV en el urbano de alta
            # densidad no tiene tabla en el Anexo 6 y su sección se deduce a potencia constante.
            kv_a, nota = tension_adaptada(kv, sector, registro, fecha=fecha)
            if nota:
                letra = letra_de_tension(anexo2, kv_a) or letra
                if round(kv, 1) not in TENSIONES_DEL_ANEXO_6:
                    try:
                        seccion = seccion_a_potencia_constante(anexo6, inst.material, inst.seccion_mm2, kv, kv_a)
                        nota += f'; {inst.material} {inst.seccion_mm2:g} mm2 a {seccion:g} mm2'
                    except VnrGuiaError as exc:
                        nota += f'; {exc}: se conserva su sección'
                    kv = kv_a
                cambio = (getattr(s, 'nominal_kv', None), kv_a)
                cambios_mt.setdefault(cambio, [0, nota.split(';')[0]])[0] += len(partes)
        for zona, largo in sorted(partes.items()):
            if nota:
                notas_mt[f'{s.section_id}/{zona}'] = nota
            tramos[inst.nivel].append((Tramo(f'{s.section_id}/{zona}', inst.material, seccion, largo,
                                             inst.subterranea, zona, corrosivo(x, y),
                                             kv=kv,
                                             fases=inst.conductores if inst.nivel == 'BT' else 3,
                                             sed=sed, especial=esp,
                                             sed_adaptada=tipo_por_sed.get(sed, '') if inst.nivel == 'BT' else ''),
                                       letra))
    adaptados_mt = _adaptar_conservando([t for t, _ in tramos['MT']], adaptar_red_mt, sector, registro, anexo6,
                                        huecos, fecha)
    adaptados_mt = [replace(a, regla=f'{a.regla}; {notas_mt[a.existente.codigo]}')
                    if a.existente.codigo in notas_mt else a for a in adaptados_mt]
    for (kv0, kv1), (n, nota) in sorted(cambios_mt.items(), key=lambda kv: str(kv[0])):
        criterios.append(f'{n} porciones de tramo MT de {texto_kv(kv0)} pasan a {texto_kv(kv1)} ({nota})')
    for nota, n in sorted(Counter(pasan_a_bt).items()):                                    # 108:RF-154
        criterios.append(f'{n} tramos: {nota}')
    adaptados_bt = _adaptar_conservando([t for t, _ in tramos['BT']], adaptar_red_bt, sector, registro, anexo6,
                                        huecos, fecha)
    # 108:RF-115 (art. 26.4): la BT adaptada a la tensión de la regla de su sector, si la fija.
    v_bt = registro.regla(f'vnr.adaptacion.{sector}.bt', fecha)
    tension_v = (v_bt.regla.valor or {}).get('tension_v')
    letra_bt = letra_de_tension(anexo2, float(tension_v) / 1000.0, baja=True) if tension_v else None
    items: list[ItemMetrado] = list(conservados)
    for nivel, adaptados in (('MT', adaptados_mt), ('BT', adaptados_bt)):
        por_letra: dict[str, list[TramoAdaptado]] = {}
        cambian = 0
        for (_, letra), a in zip(tramos[nivel], adaptados, strict=True):
            destino = letra or ('D' if nivel == 'MT' else 'X')
            if nivel == 'BT' and letra_bt:
                cambian += destino != letra_bt
                destino = letra_bt
            por_letra.setdefault(destino, []).append(a)
        if cambian:
            criterios.append(f'{cambian} porciones de tramo BT pasan a {tension_v} V '
                             f'({v_bt.norma.acto}, {v_bt.regla.articulo_o_anexo}.4)')
        for letra, grupo in sorted(por_letra.items()):
            items += items_de_red(grupo, anexo2, nivel, letra, postes=postes[nivel], por_tramo=partidas)
    for nivel, adaptados, tabla in (('MT', adaptados_mt, 'tabla_44'), ('BT', adaptados_bt, 'tabla_47')):
        secuencia: dict[str, int] = {}
        for a in adaptados:                                                                 # 108:RF-121
            ident = a.existente.codigo.rpartition('/')[0] or a.existente.codigo
            p = partidas.get(a.existente.codigo)
            fila = {'tramo': ident, 'secuencia': secuencia.get(ident, 0)}
            if nivel == 'MT':
                fila['tension'] = p.tension if p else ''
            fila['red'] = 'S' if a.subterranea else 'A'
            if nivel == 'BT':
                fila.update(servicio='SP', codigo_sp=p.codigo if p else '', codigo_adicional='', codigo_ap='')
            fila['estructura'] = 'X' if a.subterranea else postes[nivel]
            fila['zona'] = zona_t30(a.existente.zona, a.existente.corrosivo)
            anexo4[tabla].append(fila)
            secuencia[ident] = secuencia.get(ident, 0) + 1
    for it in items_sed:
        items.append(it)
        partidas[it.origen] = it
    equipos = _equipos(modelo, sector, registro, anexo2, items, huecos, fecha)
    items.extend(adicionales)
    resultado = calcular_vnr(items, tabla_costos, sector_sicodi, registro, fecha=fecha, exigir_partidas=True)
    return EstudioVnr(z_mt.resumen(), z_bt.resumen(), adaptados_mt, adaptados_bt, seds, resultado, huecos, equipos,
                      partidas, z_mt, z_bt, criterios, anexo4)


def _adaptar_conservando(lista: list[Tramo], adaptar_red, sector: str, registro: RegistroNormativo, anexo6: Mapping,
                         huecos: list[str], fecha: str | None) -> list[TramoAdaptado]:
    """108:RF-28: la red de un nivel adaptada; un tramo sin equivalencia en el Anexo 6 se conserva con lo instalado.

    Prueba con otras empresas del 2026-12-05: el Anexo 2 codifica el AA protegido y el Anexo 6 no trae su fila, y un
    solo tramo así cortaba el estudio entero. Se aplica «siempre y cuando exista la equivalencia respectiva» (art.
    23.6): el tramo queda como está, se valoriza con su código y se nombra en los huecos. Los demás, con el tope del
    sistema (arts. 28.7 y 31.3), como siempre, en el mismo orden."""
    fallos: dict[int, str] = {}
    for i, t in enumerate(lista):
        try:
            adaptar_red([t], sector, registro, anexo6, fecha=fecha)
        except VnrGuiaError as exc:
            fallos[i] = str(exc)
    if not fallos:
        return adaptar_red(lista, sector, registro, anexo6, fecha=fecha)
    resto = iter(adaptar_red([t for i, t in enumerate(lista) if i not in fallos], sector, registro, anexo6,
                             fecha=fecha))
    salida = []
    for i, t in enumerate(lista):
        if i in fallos:
            huecos.append(f'tramo {t.codigo}: {fallos[i]}; se conserva lo instalado y se valoriza con su código '
                          '(art. 23.6)')
            salida.append(TramoAdaptado(t, t.material, t.seccion_mm2, t.subterranea,
                                        'RCD 232-2017-OS/CD, art. 23.6: sin equivalencia en el Anexo 6, se conserva '
                                        'lo instalado (108:RF-28)'))
        else:
            salida.append(next(resto))
    return salida


def _equipos(modelo, sector: str, registro: RegistroNormativo, anexo2: Mapping, items: list[ItemMetrado],
             huecos: list[str], fecha: str | None) -> list[dict]:
    """108:RF-23 — los equipos de protección y seccionamiento y los del componente C4 (bancos, reguladores y
    pararrayos), por su prefijo del Anexo 2: las maniobras del modelo, los bancos y los reguladores, y los que el lector
    no modela para el flujo (``equipos_no_modelados``: seccionadores cerrados y pararrayos). La Guía adapta los de
    EQUIPO_POR_PREFIJO; el resto se conserva. Uno por partida y tensión, con su cantidad."""
    tramos = {s.section_id: s for s in modelo.sections}
    tensiones = [s.nominal_kv for s in modelo.sections if s.nominal_kv and s.nominal_kv >= 1.0]  # la de la MT
    kv_red = max(set(tensiones), key=tensiones.count) if tensiones else None
    cuenta: dict[tuple[str, float | None, bool], int] = {}
    for w in modelo.switches:
        tramo = tramos.get(w.section_id)
        sub = bool(tramo and tramo.overhead is False)
        clave = ((w.kind or ('SL' if w.sectionalizer else '')).upper(), (tramo.nominal_kv if tramo else None) or kv_red, sub)
        cuenta[clave] = cuenta.get(clave, 0) + 1
    for prefijo, lista in (('BC', getattr(modelo, 'capacitors', [])), ('BR', getattr(modelo, 'regulators', []))):
        if lista:
            cuenta[(prefijo, kv_red, False)] = cuenta.get((prefijo, kv_red, False), 0) + len(lista)
    for prefijo, n in (getattr(modelo, 'metadata', {}) or {}).get('equipos_no_modelados', {}).items():
        cuenta[(str(prefijo).upper(), kv_red, False)] = cuenta.get((str(prefijo).upper(), kv_red, False), 0) + int(n)
    salida, notas = [], set()
    for (prefijo, kv, sub), n in sorted(cuenta.items(), key=lambda x: (x[0][0], x[0][1] or 0, x[0][2])):
        if not prefijo:
            huecos.append(f'{_cuenta(n, "equipo de maniobra sin tipo en VNR-GIS: no se valoriza", "equipos de maniobra sin tipo en VNR-GIS: no se valorizan")}')
            continue
        adaptado, cita = '', ''
        if prefijo in EQUIPO_POR_PREFIJO:
            try:
                adaptado, cita = adaptar_equipo(EQUIPO_POR_PREFIJO[prefijo], sub, sector, registro, fecha=fecha)
            except VnrGuiaError as exc:
                huecos.append(f'{_cuenta(n, "equipo", "equipos")} {prefijo}: {exc}')
                continue
        try:
            codigo, nota = codigo_de_equipo(anexo2, prefijo, kv, adaptado)
        except VnrGuiaError as exc:
            huecos.append(f'{_cuenta(n, "equipo", "equipos")} {prefijo}: {exc}')
            continue
        letra = letra_de_tension(anexo2, kv) if kv else None
        if letra is None:
            huecos.append(f'{_cuenta(n, "equipo", "equipos")} {prefijo}: tensión {kv} kV sin código en la Tabla 9 del Anexo 3; no se valoriza')
            continue
        notas.add(nota)
        items.append(ItemMetrado(codigo, n, letra, 'X' if sub else POSTES[sector], f'{_cuenta(n, "equipo", "equipos")} {prefijo}'))
        salida.append({'prefijo': prefijo, 'cantidad': n, 'kv': kv, 'subterraneo': sub, 'adaptado': adaptado,
                       'codigo': codigo, 'regla': cita})
    huecos.extend(sorted(notas))
    return salida

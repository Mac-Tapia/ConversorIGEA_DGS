"""El libro único de clientes libres e importantes de todos los F-100 de un área, con su potencia por año
(107:RF-257 a RF-261).

Usuario, 2026-12-23: «debes unir todos los clientes libres, importantes, nuevos y existentes del formato 100 en un solo
libro, en una sola columna, y en otras columnas los años en que van a ingresar sus potencias por partes según
cronograma, de todos los años desde la vigencia del PIT hasta ahora».

De cada libro se leen dos clases de hoja:

- **F-116**, la máxima demanda de cada usuario libre y demanda incorporada por año: los que ya existen y los nuevos ya
  aceptados en la proyección;
- las hojas de **solicitudes** («Factib…», «Solicitudes», «Clientes libres»…): cualquiera con una columna de cliente y
  una fila de años, aunque el regulador no la haya aceptado, con su cronograma y con lo que se resolvió.

La misma carga sale en varios planes. Se reconoce por su nombre sin forma societaria y su barra; en cada año vale la
potencia del documento más reciente que lo cubre, y las demás quedan en la hoja de detalle, con su libro y su fila.
Un año sin dato queda vacío: no se copia del anterior ni se estima.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

__all__ = ['escribir_libro_clientes', 'leer_f100', 'unir_clientes']

_COLUMNAS = (
    ('sistema', r'sistema|zonal'),
    ('barra', r'^barra|^nt$'),
    ('set', r'subestacion|^set\b'),
    ('tension', r'tension'),
    ('proyecto', r'nombre del proyecto'),
    ('cliente', r'cliente libre|nombre del (cliente|usuario)|^nombre|^descripcion|^clientes?$|^usuarios?( libres?)?$|'
                r'razon social'),
    ('fecha', r'fecha'),
    ('actividad', r'actividad|tipo de carga'),
    ('clase', r'nueva o ampliacion'),
    ('aceptada', r'aceptad'),
    ('maxima', r'maxima demanda|^md\b'),
)
_SOCIEDAD = re.compile(r'\b(s\s*a\s*c|s\s*a\s*a|s\s*a|e\s*i\s*r\s*l|s\s*r\s*l|s\s*c\s*r\s*l|sociedad anonima( cerrada| abierta)?|'
                       r'empresa individual de responsabilidad limitada)\b')


def _plano(v: Any) -> str:
    t = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', t).strip()


def _clave(cliente: str, barra: str) -> tuple[str, str]:
    t = re.sub(r'[^a-z0-9]+', ' ', _plano(cliente))
    t = _SOCIEDAD.sub(' ', re.sub(r'\bnis\b[ 0-9]*|\b\d{6,}\b', ' ', t))
    # «AAA010A» es una de las celdas de la barra «AAA010».
    return ' '.join(t.split()), re.sub(r'(?<=\d)[a-z]$', '', re.sub(r'[^a-z0-9]', '', _plano(barra)))


def _anios(fila: Sequence[Any]) -> dict[int, int]:
    """Columna → año del primer bloque de años consecutivos (cuatro o más) de la fila."""
    bloque: dict[int, int] = {}
    for c, v in enumerate(fila):
        t = re.fullmatch(r'\s*(20\d\d)(?:\.0)?\s*(?:\(\d\))?\s*', str(v))
        a = int(t[1]) if t else None
        if a and (not bloque or (a == bloque[c - 1] + 1 if c - 1 in bloque else False)):
            bloque[c] = a
        elif bloque:
            if len(bloque) >= 4:
                return bloque
            bloque = {c: a} if a else {}
    return bloque if len(bloque) >= 4 else {}


def _numero(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if v == v else None
    try:
        return float(str(v).strip().replace(',', '.'))
    except ValueError:
        return None


def _tabla(filas: Sequence[Sequence[Any]]) -> tuple[int, dict[int, int], dict[str, int], dict[str, str]] | None:
    """La fila de los años, sus columnas, la columna de cada dato y el rótulo de cada una; ``None`` si no es una lista."""
    for i, fila in enumerate(filas[:25]):
        anios = _anios(fila)
        if not anios:
            continue
        cols: dict[str, int] = {}
        rotulos: dict[str, str] = {}
        primero = min(anios)
        for c in range(max(map(len, filas[max(0, i - 2):i + 1]))):
            if c in anios:
                continue
            celdas = [_plano(f[c]) for f in filas[max(0, i - 2):i + 1] if c < len(f) and f[c] != '']
            t = ' '.join(celdas)                    # un rótulo partido en varias filas; o uno solo bajo el título de la hoja
            for nombre, regla in _COLUMNAS:
                if nombre not in cols and any(re.search(regla, x) for x in (t, *celdas)) and (c < primero or nombre == 'aceptada'):
                    cols[nombre], rotulos[nombre] = c, t
                    break
        if 'cliente' in cols:
            return i, anios, cols, rotulos
    return None


def _area(filas: Sequence[Sequence[Any]]) -> str:
    """El área que declara la hoja: «ÁREA DE DEMANDA: 8», en una celda o con el número en la siguiente; '' si no la dice."""
    for f in filas:
        if m := re.search(r'area de demanda\s*:?\s*(\d{1,2})(?:\.0)?\b', ' '.join(_plano(v) for v in f if v != '')):
            return m[1].zfill(2)
    return ''


def leer_f100(ruta: str | Path, fuente: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Las cargas de un libro F-100: una por cliente y hoja, con ``potencias`` (año → MW) y su procedencia.

    ``fuente``: ``plan`` («2025-2029»), ``etapa``, ``empresa``, ``orden`` (el mayor manda) y ``documento``."""
    from python_calamine import CalamineWorkbook

    libro = CalamineWorkbook.from_path(str(ruta))
    out: list[dict[str, Any]] = []
    # Los F-100 del primer PIT (2013-2017) no tienen F-116: la potencia no coincidente de cada usuario está en el F-118.
    numero = '116' if any(re.fullmatch(r'f-? ?_?116', _plano(x)) for x in libro.sheet_names) else '118'
    for hoja in libro.sheet_names:
        h = _plano(hoja)
        es_f116 = bool(re.fullmatch(rf'f-? ?_?{numero}', h))
        if not es_f116 and not re.search(r'factib|solicit|client|usuarios? libre|nuev\w* carga|carga\w* nuev|encuesta', h):
            continue
        filas = libro.get_sheet_by_name(hoja).to_python()
        if not (t := _tabla(filas)):
            continue
        i, anios, cols, rotulos = t
        if es_f116 and numero == '118' and 'no coincidente' not in _plano(' '.join(str(v) for f in filas[:i] for v in f)):
            continue                                # en los libros nuevos el F-118 es la potencia coincidente
        nuevos = bool(re.search(r'nuev[oa]s? (clientes?|cargas?|demandas?)', _plano(' '.join(
            str(v) for f in filas[:i] for v in f if isinstance(v, str)))))
        area = _area(filas[:i])
        en_kw = bool(re.search(r'\(kw\)', rotulos.get('maxima', '')))
        arrastre: dict[str, Any] = {}
        for n, fila in enumerate(filas[i + 1:], i + 2):
            def celda(k: str) -> Any:
                c = cols.get(k)
                return fila[c] if c is not None and c < len(fila) else ''
            for k in ('sistema', 'set', 'barra'):   # celdas combinadas: el valor solo está en la primera
                if str(celda(k)).strip():
                    arrastre[k] = str(celda(k)).strip()
            cliente = re.sub(r'\s+', ' ', str(celda('cliente'))).strip(' -')
            if not re.search(r'[A-Za-z]{2}', cliente) or re.match(r'(sub)?total', _plano(cliente)):
                continue
            pot = {a: v for c, a in anios.items() if c < len(fila) and (v := _numero(fila[c])) is not None}
            maxima = _numero(celda('maxima'))
            if maxima is not None and en_kw:
                maxima /= 1000.0
            if not pot and maxima is None:
                continue
            out.append({
                **{k: fuente.get(k, '') for k in ('plan', 'etapa', 'empresa', 'documento')}, 'orden': fuente.get('orden', 0),
                'area': area, 'hoja': hoja, 'fila': n, 'tipo': 'F-116' if es_f116 else 'solicitud', 'cliente': cliente,
                **{k: arrastre.get(k, '') for k in ('sistema', 'set', 'barra')},
                'tension': _numero(celda('tension')), 'proyecto': str(celda('proyecto')).strip(' -'),
                'fecha': str(celda('fecha')).strip(' -')[:10], 'actividad': str(celda('actividad')).strip(' -'),
                'clase': str(celda('clase')).strip(' -') or ('Nueva' if nuevos and not es_f116 else ''), 'aceptada': str(celda('aceptada')).strip(' -'),
                'maxima_mw': maxima, 'potencias': pot})
    return out


def _por_documento(grupo: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Un documento puede traer varios suministros del mismo cliente en la misma barra: se suman, no se pisan."""
    docs: dict[tuple[Any, ...], dict[str, Any]] = {}
    for g in sorted(grupo, key=lambda x: x['orden']):
        k = (g['orden'], g['documento'], g['tipo'], g['hoja'])
        if k not in docs:
            docs[k] = {**g, 'potencias': dict(g['potencias']), 'suministros': 1}
            continue
        d = docs[k]
        d['suministros'] += 1
        for a, v in g['potencias'].items():
            d['potencias'][a] = d['potencias'].get(a, 0.0) + v
        if g['maxima_mw'] is not None:
            d['maxima_mw'] = (d['maxima_mw'] or 0.0) + g['maxima_mw']
    return list(docs.values())


def _estado(docs: Sequence[Mapping[str, Any]], pot: Mapping[int, float]) -> str:
    """«existente», «existente con ampliación» o «nuevo», por el año 0 del primer F-116 que lo trae."""
    f116 = [g for g in docs if g['tipo'] == 'F-116' and g['potencias']]
    if f116:
        p = f116[0]['potencias']
        inicial = p[min(p)]
        if inicial <= 0:
            return 'nuevo'
        return 'existente con ampliación' if max(pot.values(), default=0) > inicial * 1.001 else 'existente'
    clases = _plano(' '.join(g['clase'] for g in docs))
    if 'amplia' in clases:
        return 'ampliación solicitada, fuera del F-116'
    return 'nuevo solicitado, fuera del F-116' if 'nuev' in clases else 'encuesta o solicitud, fuera del F-116'


_COMUNES = frozenset(
    'agricola agroindustrial agroindustrias agroindustria agro agropecuaria empresa compania corporacion grupo industria '
    'industrial industrias inversiones minera pesquera planta fundo peru peruana del los las para por con sede proyecto '
    'sistema utilizacion centro nueva nuevo servicios servicio exportadora textil fabrica predio ampliacion carga potencia '
    'media tension suministro electrificacion habilitacion urbana comercial tienda'.split())


def _propias(nombre: str) -> frozenset[str]:
    """Las palabras que distinguen a un cliente: sin las comunes a muchos («agrícola», «planta»…)."""
    return frozenset(p for p in nombre.split() if (len(p) > 2 or p.isdigit()) and p not in _COMUNES)


def _mismo_cliente(a: str, b: str) -> bool:
    """¿Dos nombres de una misma barra son el mismo cliente? Lo son con las mismas palabras propias, o si uno las lleva
    todas y son dos o más: por una sola, una textil «del Valle» quedaría unida al condominio «Valle Mar»."""
    pa, pb = _propias(a), _propias(b)
    if {p for p in pa if p.isdigit()} != {p for p in pb if p.isdigit()}:
        return False                                # «Planta 1» y «Planta 2»
    corto, comunes = min(pa, pb, key=len), pa & pb
    if corto != comunes or not any(len(p) > 3 for p in corto):
        return False
    if pa == pb:
        ca, cb = ({p for p in x.split() if p in _COMUNES} for x in (a, b))
        return not (ca - cb and cb - ca)            # «Agrícola Mercurio» y «Minera Mercurio» no son el mismo
    return sum(len(p) > 3 for p in corto) >= 2


_AGREGADO = re.compile(r'^(nuevos clientes|otros( clientes)?|cargas nuevas|nuevas cargas)\b')


def unir_clientes(cargas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Una fila por cliente y barra; en cada año, la potencia del documento más reciente que cubre su barra.

    El F-116 manda sobre las solicitudes: es lo que entró en la proyección; una solicitud solo da potencia cuando ningún
    F-116 trae al cliente, y así se dice en su estado. Dos nombres distintos se unen si comparten la barra, las palabras
    propias de uno son todas del otro y no hay un segundo candidato; con duda quedan en ``dudosos`` y no se unen."""
    grupos: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for c in cargas:
        grupos.setdefault(_clave(c['cliente'], c['barra']), []).append(c)
    por_barra: dict[str, list[tuple[str, str]]] = {}
    por_nombre: dict[str, list[tuple[str, str]]] = {}
    for k in grupos:
        por_barra.setdefault(k[1], []).append(k)
        if k[1]:
            por_nombre.setdefault(k[0], []).append(k)
    dudosos: list[dict[str, Any]] = []
    docs_de = {k: {(g['documento'], g['tipo'], g['hoja']) for g in v} for k, v in grupos.items()}
    for k in sorted(grupos, key=lambda x: (max(g['orden'] for g in grupos[x]), x)):
        if not k[1]:                                # solicitud sin barra: vale si el nombre está en una sola
            cand = por_nombre.get(k[0], [])
        else:
            # Dos nombres de una misma hoja son dos clientes: el propio documento los separa.
            cand = [q for q in por_barra[k[1]] if q != k and q in grupos and not docs_de[k] & docs_de[q]
                    and _mismo_cliente(k[0], q[0])]
        cand = [q for q in cand if q in grupos]
        if len(cand) == 1:
            q = cand[0]
            grupos[q] = grupos[q] + grupos.pop(k)
            docs_de[q] |= docs_de[k]
        elif cand:
            dudosos.append({'cliente': grupos[k][0]['cliente'], 'barra': grupos[k][0]['barra'],
                            'parecidos': [f"{grupos[q][0]['cliente']} ({grupos[q][0]['barra']})" for q in cand]})
    # El plan que gobierna cada año: el más reciente cuyo F-116 lo cubre. Si ese plan ya no trae a un cliente, su
    # proyección antigua no vale: se mudó de barra o se retiró, y sumarla contaría dos veces la misma carga.
    # Dentro de un plan cada F-100 trae el área entera (el de cada titular, el aprobado y el de la modificatoria), así que
    # tampoco se suman: en cada barra y año manda el último documento que trae la barra.
    gobierna: dict[int, tuple[int, str]] = {}
    manda: dict[tuple[str, str, int], tuple[int, str]] = {}     # (plan, barra, año) -> (orden, documento)
    en_plan: dict[tuple[str, str], dict[tuple[int, str], set[str]]] = {}    # (plan, cliente) -> documento -> sus barras
    cubre: dict[tuple[int, str], set[int]] = {}                 # documento -> sus años
    agregadas: set[tuple[str, str]] = set()         # (plan, barra) con una fila «Nuevos clientes»
    for k, grupo in grupos.items():
        for g in grupo:
            if g['tipo'] == 'F-116':
                for a in g['potencias']:
                    gobierna[a] = max(gobierna.get(a, (-1, '')), (g['orden'], g['plan']))
                    b = (g['plan'], k[1], a)
                    manda[b] = max(manda.get(b, (-1, '')), (g['orden'], g['documento']))
                cubre.setdefault((g['orden'], g['documento']), set()).update(g['potencias'])
                en_plan.setdefault((g['plan'], k[0]), {}).setdefault((g['orden'], g['documento']), set()).add(k[1])
                if _AGREGADO.match(k[0]):
                    agregadas.add((g['plan'], k[1]))

    def mudado(g: Mapping[str, Any], k: tuple[str, str], a: int) -> bool:
        """Un documento posterior del plan que cubre el año trae al cliente en una barra donde este no lo tenía."""
        docs = en_plan[g['plan'], k[0]]
        suyas = docs[g['orden'], g['documento']]
        return any(d > (g['orden'], g['documento']) and a in cubre[d] and k[1] not in b and b - suyas for d, b in docs.items())

    clientes = []
    for k, grupo in grupos.items():
        docs = _por_documento(grupo)
        base = [g for g in docs if g['tipo'] == 'F-116'] or docs
        pot: dict[int, float] = {}
        origen: dict[int, str] = {}
        for g in base:                              # del más antiguo al más reciente: el último que cubre el año manda
            for a, v in g['potencias'].items():
                if g['tipo'] != 'F-116' or (g['plan'] == gobierna[a][1] and not mudado(g, k, a)
                                            and manda[g['plan'], k[1], a] == (g['orden'], g['documento'])):
                    pot[a], origen[a] = v, f"{g['plan']} {g['etapa']}".strip()
        estado = _estado(docs, pot)
        if not pot:
            estado = 'propuesto, no recogido en el último F-100 de su plan'
        elif _AGREGADO.match(k[0]):
            estado = 'agregado de su barra (el F-100 no los nombra)'
        elif 'fuera del F-116' in estado and any((g['plan'], k[1]) in agregadas for g in docs):
            estado = 'nuevo, incluido en el agregado «Nuevos clientes» de su barra'
        solic = [g for g in docs if g['tipo'] != 'F-116']

        def primero(k: str, base: Sequence[Mapping[str, Any]] = base, solic: Sequence[Mapping[str, Any]] = solic) -> Any:
            return next((g[k] for g in [*reversed(base), *reversed(solic)] if g[k] not in ('', None)), '')
        clientes.append({
            'cliente': base[-1]['cliente'], 'estado': estado, **{c: primero(c) for c in (
                'sistema', 'set', 'barra', 'tension', 'empresa', 'actividad', 'proyecto', 'maxima_mw')},
            'ingreso': next((a for a in sorted(pot) if pot[a] > 0), None), 'suministros': base[-1]['suministros'],
            'planes': sorted({g['plan'] for g in docs}), 'potencias': dict(sorted(pot.items())), 'origen': origen,
            'otros_nombres': sorted({g['cliente'] for g in grupo} - {base[-1]['cliente']}),
            'aceptada': next((g['aceptada'] for g in reversed(solic) if g['aceptada']), '')})
    clientes.sort(key=lambda c: (_plano(c['cliente']), c['barra']))
    return {'clientes': clientes, 'anios': sorted({a for c in clientes for a in c['potencias']}), 'dudosos': dudosos,
            'estados': dict(Counter(c['estado'] for c in clientes))}


def escribir_libro_clientes(destino: str | Path, cargas: Sequence[Mapping[str, Any]],
                            fuentes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """El libro: clientes por año, lo que entra cada año, el detalle por documento y las fuentes con su resultado."""
    from .libro_historico import escribir_hojas

    u = unir_clientes(cargas)
    anios = u['anios']
    fijas = (('Cliente', 'cliente', 46), ('Estado', 'estado', 30), ('Sistema eléctrico', 'sistema', 18), ('SET', 'set', 18),
             ('Barra', 'barra', 12), ('Tensión (kV)', 'tension', 11), ('Empresa', 'empresa', 13),
             ('Actividad', 'actividad', 18), ('Máxima declarada (MW)', 'maxima_mw', 12),
             ('Primer año con potencia', 'ingreso', 12))
    hojas: list[tuple[str, str, Sequence[str], Sequence[Sequence[Any]], Sequence[float]]] = []

    def hoja(*x: Any) -> None:
        hojas.append(x)
    cl = u['clientes']
    ancho = [w for _, _, w in fijas]
    hoja('Clientes por año (MW)', 'Potencia de cada cliente en MW. En cada año manda el F-100 más reciente que lo cubre; '
         'vacío = ningún F-100 trae ese año.',
         [t for t, _, _ in fijas] + ['Otros nombres', 'Planes que lo traen'] + [str(a) for a in anios],
         [[c[k] for _, k, _ in fijas] + ['; '.join(c['otros_nombres']), ', '.join(c['planes'])]
          + [c['potencias'].get(a) for a in anios] for c in cl],
         ancho + [30, 22] + [8] * len(anios))
    entra = []
    for c in cl:
        p, antes, paso = c['potencias'], None, {}
        for a in sorted(p):
            if antes is not None and c['origen'][a] == c['origen'][antes] and abs(d := p[a] - p[antes]) > 1e-6:
                paso[a] = d
            elif antes is None and c['estado'].startswith('nuevo') and p[a] > 0:
                paso[a] = p[a]
            antes = a
        if paso:
            entra.append([c[k] for _, k, _ in fijas] + [float(sum(paso.values()))] + [paso.get(a) for a in anios])
    hoja('Ingreso por partes (MW)', 'Lo que se suma (o se retira) cada año según el cronograma de un mismo documento. El '
         'salto entre dos planes distintos no es un ingreso y no se cuenta.',
         [t for t, _, _ in fijas] + ['Total que entra'] + [str(a) for a in anios], entra, ancho + [10] + [8] * len(anios))
    det = sorted(cargas, key=lambda x: (_plano(x['cliente']), x['barra'], x['orden']))
    hoja('Detalle por documento', 'Cada aparición de cada cliente en cada F-100, con su hoja y su fila.',
         ['Cliente', 'Plan', 'Etapa', 'Empresa', 'Tipo', 'Sistema', 'SET', 'Barra', 'Proyecto', 'Nueva o ampliación',
          'Aceptada', 'Fecha', 'Máxima (MW)', 'Libro', 'Hoja', 'Fila'] + [str(a) for a in anios],
         [[x[k] for k in ('cliente', 'plan', 'etapa', 'empresa', 'tipo', 'sistema', 'set', 'barra', 'proyecto', 'clase',
                          'aceptada', 'fecha', 'maxima_mw', 'documento', 'hoja', 'fila')]
          + [x['potencias'].get(a) for a in anios] for x in det],
         [46, 11, 24, 13, 10, 18, 18, 12, 30, 12, 10, 11, 10, 40, 16, 6] + [8] * len(anios))
    hoja('Fuentes', 'Los libros leídos, del más antiguo al más reciente, y los que no dieron clientes, con su causa.',
         ['Plan', 'Etapa', 'Empresa', 'Libro', 'Cargas del F-116', 'Solicitudes', 'Resultado', 'Guardado'],
         [[f.get(k, '') for k in ('plan', 'etapa', 'empresa', 'documento', 'f116', 'solicitudes', 'resultado', 'fecha')]
          for f in sorted(fuentes, key=lambda x: x.get('orden', 0))], [11, 30, 13, 60, 12, 12, 60, 11])
    hoja('Posibles repetidos', 'Clientes con un nombre parecido a varios de otro plan: no se unieron, para que los revise.',
         ['Cliente', 'Barra', 'Parecidos'], [[d['cliente'], d['barra'], '; '.join(d['parecidos'])] for d in u['dudosos']],
         [46, 12, 90])
    escribir_hojas(destino, hojas)
    return {'libro': str(destino), 'clientes': len(cl), 'anios': anios, 'estados': u['estados'],
            'cargas': len(cargas), 'fuentes': len(fuentes)}

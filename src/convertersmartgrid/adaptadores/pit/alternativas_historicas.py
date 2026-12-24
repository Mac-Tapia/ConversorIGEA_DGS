"""La lista de alternativas que se compararon en cada PIT y en sus modificatorias, con su costo y la elegida
(107:RF-262 a RF-265).

Usuario, 2026-12-23: «haz el listado de alternativas de cada periodo y sus modificatorias desde el inicio de la vigencia
del PIT; eso debe ser insumo importante para el entrenamiento y las alternativas de proyectos propuestas en el PIT
nuevo».

Tanto las memorias de los titulares como los informes del regulador las escriben igual: el problema, «Alternativa 1: …»,
«Alternativa 2: …», el cuadro con el valor presente de cada una y «Alternativa seleccionada». De ahí sale un **grupo**:
las alternativas excluyentes de un mismo problema. Cada grupo guarda documento y página; un costo que el cuadro no trae
queda vacío y un grupo sin elegida lo dice. Nada se completa: es un ejemplo del que se aprende, y un dato supuesto
enseñaría algo que nadie decidió.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .observaciones_historicas import renglones, texto_plano

__all__ = ['escribir_alternativas', 'extraer_alternativas', 'obras_en', 'sin_repetidos']

_ID = r'(?:n[°ºo.]*\s*)?(0?\d{1,2}(?:\.\d{1,2}(?!\d))?|[A-H]|I{1,3}|IV|V)\b'
_DEF = re.compile(r'^\W{0,4}alternativa\s+' + _ID + r'\s*(?:[:.(–-]\s*(.*)|$)', re.I)
_FILA = re.compile(r'^\W{0,4}alternativa\s+' + _ID + r'\s*:?\s+(.*)$', re.I)
_ELEGIDA = re.compile(r'alternativa\s+(?:seleccionada|elegida|ganadora|recomendada|[oó]ptima|de\s+m[ií]nimo\s+costo)\s*:?\s*(?:es\s+la\s+)?'
                      r'(?:alterna\s?tiva\s+)?' + _ID, re.I)       # el PDF parte palabras: «Alterna tiva 2»
_MENOR = re.compile(r'alternativa\s+' + _ID + r'[^.]{0,80}(?:menor\s+costo|m[ií]nimo\s+costo|m[aá]s\s+econ[oó]mica|mejor\s+opci[oó]n|'
                    r'menor\s+valor)', re.I)
_FIN = re.compile(r'^\W*(?:(?:ambas|las|todas las|estas|dichas)\s+(?:\w+\s+)?alternativas|cuadro\s+n|figura\s+n?|al respecto|'
                  r'de acuerdo|por lo (?:expuesto|tanto|anterior)|en ese sentido|finalmente|fuente:|en el siguiente cuadro|'
                  r'del an[aá]lisis|la evaluaci[oó]n)', re.I)
_TITULO = re.compile(r'^\s*(?:\d{1,2}(?:\.\d{1,2}){1,5}\.?|[a-z]\))\s+(?=[A-ZÁÉÍÓÚÑ])(.{6,})$')
_SISTEMA = re.compile(r'(?i:sistema)(?:\s+(?i:el[eé]ctrico))?\s*:?\s+(?!(?i:el[eé]ctrico)\b)([A-ZÁÉÍÓÚÑ][\wáéíóúñ]*(?:\s*[-–]?\s*(?:y\s+)?'
                      r'[A-ZÁÉÍÓÚÑ][\wáéíóúñ]*){0,4})')
_NUM = re.compile(r'^-?\d{1,3}(?:[ ,.]\d{3})*(?:[.,]\d+)?$|^-?\d+(?:[.,]\d+)?$|^-$')

#: El cuadro año a año de una sola alternativa cierra con su valor presente: «VP (12%) 43 114 586.4».
_VP = re.compile(r'^\W*(?:VP|valor presente|VAN)\s*(?:\(\s*\d+(?:[.,]\d+)?\s*%\s*\))?\s*(?:\(?US\$\)?)?\s*:?\s+(-?\d[\d ,.]*)$', re.I)
_MENCION = re.compile(r'\balternativa\s+' + _ID, re.I)
#: Pies de esquema y cuadros de resultados que empiezan por «Alternativa 1», pero no describen ninguna.
_NO_DESCRIBE = re.compile(r'^\W*(?:esquema|diagrama|figura|unifilar|sin sobrecarga|contingencia|equipo)|\bsin sobrecargas sin\b', re.I)

#: Tipo de obra → palabras que la reconocen en la descripción, sin tildes.
_OBRAS = (
    ('SET nueva', r'nuevas?\s+(?:set|s\.?e\.?|subestacion)'),
    ('Línea nueva o refuerzo', r'\bl\.?\s?t\.?\b|linea(?:s)? de transmision|nueva linea|\d+ ?km\b'),
    ('Segundo circuito o terna', r'segund[ao]\s+(?:terna|circuito)|doble terna|2da terna|2do circuito'),
    ('Transformador', r'\btp\b|\btr\b|transformador'),
    ('Rotación de transformador', r'rotaci|rotad|traslad|reubic'),
    ('Compensación reactiva', r'banco|capacitor|condensador|svc|compensaci'),
    ('Celdas', r'celda'),
    ('Cambio de conductor', r'repotenci|cambio de conductor|recalibr|reconductor'),
    ('Cambio de tensión', r'cambio de (?:nivel de )?tension|conversion a'),
    ('Traslado de carga', r'(?:traslad|transfer)\w*\s+(?:de\s+)?(?:la\s+)?carga'),
)


#: Más que esto no es el valor presente de una alternativa, sino dos casillas pegadas.
_TOPE = 1e8


def obras_en(texto: str) -> dict[str, Any]:
    """Las obras que nombra una alternativa: tipos, tensiones (kV), potencias (MVA), longitudes (km) y año."""
    t = texto_plano(texto)

    def valores(patron: str) -> list[float]:
        return sorted({float(x.replace(' ', '').replace(',', '.')) for m in re.findall(patron, t)
                       for x in re.split(r'[/-]', m) if re.search(r'\d', x)})
    n = r'(\d+(?:[.,]\d+)?(?:\s?[/-]\s?\d+(?:[.,]\d+)?)*)\s?'
    return {'tipos': [k for k, p in _OBRAS if re.search(p, t)], 'kv': valores(n + 'kv'), 'mva': valores(n + 'mva'),
            'km': valores(n + r'km\b'), 'anios': sorted({int(a) for a in re.findall(r'\b(20[0-6]\d)\b', t)})}


def _numeros(resto: str) -> list[float | None]:
    """Los números de una fila del cuadro. Los miles van separados por un espacio o una coma, y «-» es una casilla vacía."""
    resto = re.sub(r'(?<=\d)[ ,](?=\d{3}(?!\d))', '', re.sub(r'(?<=\d),(?=\s|$)', '', resto.strip()))
    partes = resto.split()
    # Un cuadro trae tres casillas o más; con dos, solo si la última es un monto: «Alternativa 1 2028 5» no lo es.
    if len(partes) < 2 or not all(_NUM.match(p) for p in partes) or (len(partes) == 2 and len(partes[1].split('.')[0]) < 6):
        return []
    out = [None if p == '-' else float(re.sub(r',(\d{1,2})$', r'.\1', p).replace(',', '')) for p in partes]
    # Dos casillas separadas por un solo espacio («967 875 640 335») se leen como un número: no se sabe dónde cortar.
    return [None if v is not None and abs(v) >= _TOPE else v for v in out]


def _monto(t: str) -> float | None:
    """Un único monto de seis cifras o más en el renglón; un año, una potencia o dos números no lo son."""
    t = re.sub(r'(?<=\d)[ ,](?=\d{3}(?!\d))', '', t.strip())
    if not re.fullmatch(r'\d{6,}(?:[.,]\d{1,2})?', t):
        return None
    v = float(t.replace(',', '.'))
    return v if v < _TOPE else None


def _describe(a: Mapping[str, Any]) -> bool:
    return bool(obras_en(a['descripcion'])['tipos']) and not _NO_DESCRIBE.search(a['descripcion'])


def _id(x: str) -> str:
    x = x.upper()
    return str({'I': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5}.get(x) or (int(x) if x.isdigit() else x.lstrip('0')))


def _orden(k: str) -> tuple[float, str]:
    return (float(k), '') if k[0].isdigit() else (99.0, k)          # 1, 1.1, 2 … y después A, B


def extraer_alternativas(paginas: Sequence[Mapping[str, Any]], fuente: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Los grupos de alternativas de un documento. ``fuente``: ``plan``, ``etapa``, ``area``, ``empresa``, ``documento``."""
    filas = renglones(paginas)
    grupos: list[dict[str, Any]] = []
    titulos: list[str] = []
    contexto: list[str] = []
    sistema, g, alt = '', None, None
    mencion = ''                                    # la última alternativa nombrada: de ella es el cuadro que sigue

    def abre(pag: int) -> dict[str, Any]:
        nuevo = {**{k: fuente.get(k, '') for k in ('plan', 'etapa', 'area', 'empresa', 'documento')}, 'pagina': pag,
                 'sistema': sistema, 'titulo': titulos[-1] if titulos else '', 'problema': ' '.join(contexto[-14:])[-900:],
                 'alternativas': {}, 'elegida': '', 'razon': ''}
        grupos.append(nuevo)
        return nuevo

    for i, (pag, r) in enumerate(filas):
        if re.search(r'\.{6,}', r):
            continue                                # el índice
        if m := _TITULO.match(r):
            titulos.append(m[1].strip())
            if g and (g['elegida'] or pag - g['pagina'] > 3):
                g = None
            alt = None
        if m := _SISTEMA.search(r):
            sistema = m[1].strip()
        if (m := _VP.match(r)) and mencion and (v := _monto(m[1])) is not None:
            # El cuadro va a veces en otro apartado que la descripción: se busca el último grupo que la describe.
            if h := next((x for x in reversed(grupos) if pag - x['pagina'] <= 40 and mencion in x['alternativas']
                          and not x['alternativas'][mencion]['costos'] and (x is g or _describe(x['alternativas'][mencion]))), None):
                h['alternativas'][mencion]['costos'], g = [v], h
            alt = None
            continue
        sigue = filas[i + 1][1] if i + 1 < len(filas) else ''
        if (alt is not None and not alt['costos'] and alt['descripcion'] and re.match(r'^\W*alternativa\b', sigue, re.I)
                and (v := _monto(r)) is not None):
            alt['costos'], alt = [v], None          # el cuadro de comparación parte la fila: la descripción y, abajo, el monto
            continue
        if m := list(_MENCION.finditer(r)):
            mencion = _id(m[-1][1])
        if (m := _ELEGIDA.search(r)) and g:
            g['elegida'], g['razon'], alt = _id(m[1]), g['razon'] or 'la señala el cuadro del documento', None
            continue
        fila = _FILA.match(r)
        nums = _numeros(fila[2]) if fila else []
        if nums:
            k = _id(fila[1])
            if g is None or (k in g['alternativas'] and g['alternativas'][k]['costos']):
                g = abre(pag)
            a = g['alternativas'].setdefault(k, {'descripcion': '', 'costos': []})
            a['costos'], alt = nums, None
            continue
        d = _DEF.match(r)
        # «Alternativa 1.» al final de un párrafo es una mención, no una definición.
        if d and not (not (d[2] or '').strip() and i and not re.search(r'[.:;]\s*$|^\S{0,3}$', filas[i - 1][1])
                      and r.rstrip().endswith('.')):
            k = _id(d[1])
            if not (d[2] or '').strip() and _FIN.match(sigue):
                alt = None                          # el rótulo de su cuadro: lo que sigue no la describe
                continue
            if g is None or (k in g['alternativas'] and g['alternativas'][k]['descripcion']) or pag - g['pagina'] > 6:
                g = abre(pag)
            a = g['alternativas'].setdefault(k, {'descripcion': '', 'costos': []})
            a['descripcion'], alt = (d[2] or '').strip(), a
            continue
        if g and (m := _MENOR.search(' '.join(x for _, x in filas[i:i + 2]))) and not g['elegida'] and len(g['alternativas']) > 1:
            g['elegida'], g['razon'] = _id(m[1]), re.sub(r'\s+', ' ', ' '.join(x for _, x in filas[i:i + 3]))[:300]
        if alt is not None:
            if _FIN.match(r) or len(alt['descripcion']) > 1500:
                alt = None
            else:
                alt['descripcion'] = f"{alt['descripcion']} {r}".strip()
                continue
        contexto.append(r)
    out: list[dict[str, Any]] = []
    # El cuadro de comparación repite las alternativas descritas antes: los mismos costos, el mismo grupo.
    for n in range(len(grupos) - 1, 0, -1):
        b = grupos[n]
        suyos = {k: x['costos'][-1] for k, x in b['alternativas'].items() if x['costos'] and x['costos'][-1] is not None}
        for a in reversed(grupos[:n]):
            if b['pagina'] - a['pagina'] > 40:
                break
            if suyos and all((c := a['alternativas'].get(k, {}).get('costos')) and c[-1] == v for k, v in suyos.items()):
                a['elegida'], a['razon'] = b['elegida'] or a['elegida'], b['razon'] or a['razon']
                for k, x in b['alternativas'].items():
                    if k in a['alternativas'] and not a['alternativas'][k]['descripcion']:
                        a['alternativas'][k]['descripcion'] = x['descripcion']
                grupos.pop(n)
                break
    for g in grupos:
        for a in g['alternativas'].values():
            a['descripcion'] = re.sub(r'\s*[\uf0b7•]\s*', ' • ', a['descripcion']).removeprefix(' • ').strip()
        alts = [{'alternativa': k, **a, **obras_en(a['descripcion']),
                 'costo_total': a['costos'][-1] if a['costos'] else None, 'elegida': k == g['elegida']}
                for k, a in sorted(g['alternativas'].items(), key=lambda x: _orden(x[0]))]
        # Una mención suelta no es un grupo: hacen falta dos alternativas, o una con su costo y elegida.
        if len(alts) >= 2 or (alts and alts[0]['costos'] and g['elegida']):
            # Con obra: dos alternativas que la nombran con un dato (kV, MVA, km) o su costo. Lo demás —cómo agrupar la
            # reserva de transformadores, una nota al pie— se lista, pero no sirve de ejemplo.
            con = sum(bool(_describe(a) and (a['kv'] or a['mva'] or a['km'] or a['costo_total'] is not None)) for a in alts)
            out.append({**g, 'alternativas': alts, 'con_obra': con >= min(2, len(alts))})
    return out


def sin_repetidos(grupos: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """El mismo grupo en dos versiones de una memoria cuenta una vez; ``tambien_en`` dice los otros documentos."""
    vistos: dict[tuple[Any, ...], dict[str, Any]] = {}
    for g in grupos:
        k = (g['plan'], g['area'], *((a['alternativa'], re.sub(r'\W+', '', texto_plano(a['descripcion']))[:160], a['costo_total'])
                                     for a in g['alternativas']))
        if k not in vistos:
            vistos[k] = {**g, 'tambien_en': []}
        elif g['documento'] not in (vistos[k]['documento'], *vistos[k]['tambien_en']):
            vistos[k]['tambien_en'].append(g['documento'])
    return list(vistos.values())


def escribir_alternativas(destino: str | Path, grupos: Sequence[Mapping[str, Any]],
                          fuentes: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """El libro Excel y, a su lado, el ``.jsonl`` con un grupo de obras por línea para el entrenamiento."""
    from .libro_historico import escribir_hojas

    destino, grupos = Path(destino), sin_repetidos(grupos)
    datos = ('plan', 'etapa', 'area', 'empresa', 'sistema', 'titulo')
    filas = [[g[k] for k in datos] + [n, a['alternativa'], 'sí' if a['elegida'] else '', a['descripcion'], ', '.join(a['tipos']),
              ' / '.join(f'{x:g}' for x in a['kv']), ' / '.join(f'{x:g}' for x in a['mva']), ' / '.join(f'{x:g}' for x in a['km']),
              ', '.join(map(str, a['anios'])), a['costo_total'], g['razon'] if a['elegida'] else '', g['problema'],
              g['documento'], g['pagina'], 'sí' if g['con_obra'] else 'no', ', '.join(g['tambien_en'])] for n, g in enumerate(grupos, 1) for a in g['alternativas']]
    elegidas = [(t, a['elegida']) for g in grupos if g['elegida'] and g['con_obra'] for a in g['alternativas'] for t in a['tipos']]
    planteadas, ganan = Counter(t for t, _ in elegidas), Counter(t for t, e in elegidas if e)
    escribir_hojas(destino, [
        ('Alternativas', 'Un grupo reúne las alternativas excluyentes de un mismo problema. El costo es el valor presente total '
         'del cuadro del documento, en la moneda y unidad que él usa; vacío = el documento no lo trae.',
         ['Plan', 'Etapa', 'Área', 'Empresa o autor', 'Sistema', 'Problema u obra', 'Grupo', 'Alternativa', 'Elegida',
          'Descripción', 'Tipos de obra', 'kV', 'MVA', 'km', 'Años', 'Costo total (VP)', 'Razón de la elección',
          'Texto previo', 'Documento', 'Página', 'Con obra', 'También en'], filas,
         [11, 22, 6, 16, 18, 40, 7, 10, 8, 80, 30, 14, 14, 12, 14, 16, 45, 60, 40, 7, 9, 40]),
        ('Qué se elige', 'De los grupos con elegida: cuántas veces se planteó cada tipo de obra y cuántas ganó.',
         ['Tipo de obra', 'Planteada', 'Elegida', '% elegida'],
         [[t, n, ganan[t], round(100.0 * ganan[t] / n, 1)] for t, n in planteadas.most_common()], [34, 12, 12, 12]),
        ('Fuentes', 'Los documentos leídos, y los que no traen grupos de alternativas.',
         ['Plan', 'Etapa', 'Área', 'Empresa o autor', 'Documento', 'Grupos', 'Resultado'],
         [[f.get(k, '') for k in ('plan', 'etapa', 'area', 'empresa', 'documento', 'grupos', 'resultado')] for f in fuentes],
         [11, 22, 6, 16, 60, 9, 60])])
    from ...dominio.util import publicar_duradero
    jsonl = destino.with_suffix('.jsonl')
    publicar_duradero(jsonl, ''.join(json.dumps(g, ensure_ascii=False, sort_keys=True) + '\n' for g in grupos if g['con_obra']))
    return {'libro': str(destino), 'jsonl': str(jsonl), 'grupos': len(grupos), 'alternativas': len(filas),
            'con_obra': sum(g['con_obra'] for g in grupos), 'con_elegida': sum(bool(g['elegida']) for g in grupos)}

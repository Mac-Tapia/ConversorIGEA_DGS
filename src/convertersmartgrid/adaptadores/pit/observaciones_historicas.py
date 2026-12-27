"""El archivo unido de lo que el regulador observó a cada propuesta de PIT, y lo que se repite (107:RF-252 a RF-256).

Usuario, 2026-12-23: «debe hacer también un extracto y archivo unido de observaciones que hace Osinergmin de cada PIT ya
entregado, desde su inicio o vigente, para saber cuáles son las que han sido repetidas y cometidas por las empresas».

Dos clases de documento traen las observaciones, y las dos se leen con el mismo recorrido:

- el **oficio** con su anexo («Anexo de observaciones al estudio…»): generales y específicas, numeradas;
- el **informe técnico** de cada área, en su «Análisis de las respuestas a las observaciones»: la misma lista con la
  respuesta de la empresa, el análisis del regulador y su conclusión (subsanada, parcialmente o no subsanada).

La numeración manda: un renglón solo abre una observación si lleva el número que sigue al anterior de su lista. Así un
«2.» de un cuadro o de una lista interna no parte la observación en dos. Cada observación guarda su documento y página,
y lo que no se pudo leer queda en la lista de fuentes con su causa: nada se completa ni se supone.

El tema de cada observación sale de reglas de palabras (``TEMAS``), que se escriben en el propio libro para que quien lo
lea sepa por qué se clasificó así; una observación puede tener más de un tema y, sin ninguno, queda «sin clasificar».
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

__all__ = ['CONCLUSIONES', 'TEMAS', 'conclusion_de', 'conclusiones_en', 'consolidar', 'empresa_unica',
           'escribir_libro', 'extraer', 'renglones', 'sin_repetir',
           'temas_de', 'texto_plano']

CONCLUSIONES = ('subsanada', 'parcialmente subsanada', 'no subsanada', 'sin conclusión')

#: Tema → (qué pide el regulador, palabras que lo reconocen en el texto sin tildes y en minúsculas).
TEMAS: tuple[tuple[str, str, str], ...] = (
    ('Contenido mínimo y organización del estudio', 'numerales 5.3 y 5.7 a 5.8 de la Norma Tarifas',
     r'contenido minimo|numeral 5\.[378]|resumen ejecutivo|estar organizad|relacion de (todos )?los documentos|'
     r'foliad|volumen(es)? del estudio'),
    ('Formatos incompletos o sin vínculos', 'formatos F-000 a F-500 completos y con sus fórmulas',
     r'formatos? (incomplet|de informacion general)|f-?000|formatos? .{0,60}(incomplet|no (se )?(presenta|contiene|ha))|'
     r'hojas? de calculo .{0,60}(vincul|formul)|sin (formulas|vinculos)|valores pegados'),
    ('Sustento documental ausente', 'cada valor con el documento que lo prueba',
     r'no (ha |se )?(present|adjunt|remit|inclu|sustent)\w* .{0,80}(sustent|document|archivo|informacion)|'
     r'debidamente sustentad|sin (el )?sustento|falta de sustento|trazabilidad'),
    ('Incoherencia entre el informe, los formatos y el modelo', 'las mismas obras y cifras en todos los documentos',
     r'incoheren|inconsisten|no (es|son|guardan?) (coheren|consisten|congruen|relacion)|no coincid|discrepan|difiere'),
    ('Flujos de carga y modelo de DIgSILENT', 'casos de todos los años y escenarios en el .pfd',
     r'digsilent|\.pfd|flujos? de (carga|potencia)|unifilar|diagramas? electric'),
    ('Horizonte y años de análisis', 'años 1 a 5, 8, 10 y hasta el 30 (numeral 5.9.4)',
     r'5\.9\.4|horizonte (de|del) (estudio|analisis|planeamiento)|horizonte de (30|treinta|10|diez)|ano horizonte|'
     r'periodo de proyeccion'),
    ('Alternativas y mínimo costo', 'alternativas excluyentes, comparadas a mínimo costo',
     r'alternativas?|minimo costo|valor presente|evaluacion (tecnic|economic)'),
    ('Ubicación de SET y mapas de densidad', 'ubicación con densidad de carga y terreno (8.1.4)',
     r'densidad(es)? de carga|8\.1\.4|ubicacion (georref|de la|de las|optima)|georreferenc|terreno'),
    ('Proyección de la demanda: variables y modelos', 'series oficiales y modelos validados (capítulo 6)',
     r'\bpbi\b|poblacion|econometric|variables? explicativ|modelos? tendencial|tarifa real|autocorrelac|'
     r'proyeccion de (la )?(demanda|ventas|energia)|f-?10[4-9]'),
    ('Ventas de energía y base comercial', 'ventas iguales a las de la base del regulador (SICOM)',
     r'sicom|ventas de energia|informacion comercial'),
    ('Registros de medición y factores de carga', 'registros de 15 minutos y factores FC, FCP y FPHMS',
     r'15 minutos|registros? de (medicion|los medidores|carga)|medidor|f-?10[1-3]|factor(es)? de (caracteriz|carga|'
     r'coincidencia|contribucion)|maxima demanda registrada'),
    ('Clientes libres existentes', 'clientes, barra y demanda según el SICLI',
     r'sicli|(clientes?|usuarios?) (libres?|mayores)|f-?113'),
    ('Nuevas cargas y factibilidades', 'solicitudes de los interesados con magnitud y cronograma (6.2.8, 8.1.2.c)',
     r'nuevas? (cargas?|demandas?)|demandas? (adicional|incorporad|nuev)|factibilidad|6\.2\.8|8\.1\.2|'
     r'cartas? de (suministro|solicitud|intencion)|solicitud(es)? de suministro'),
    ('Factores de pérdidas', 'factores de expansión de pérdidas vigentes', r'perdidas'),
    ('Transformación: capacidad, rotación y reserva', 'diagnóstico de transformadores, traslados y rotación primero',
     r'transformador(es)?|sobrecarga|rotacion|capacidad de transformacion|f-?20[234]|reserva'),
    ('Líneas de transmisión y N-1', 'sección, cargabilidad y confiabilidad N-1 (12.3.1)',
     r'\bn-1\b|contingencia|confiabilidad|cargabilidad|conductor|segund[ao] (terna|circuito)|doble terna'),
    ('Tensión y compensación reactiva', 'perfil de tensión y compensación (12.1.8, 12.2)',
     r'compensacion (reactiva|capacitiva)|banco(s)? de (condensador|capacitor)|(niveles|perfil|caida)(es)? de tension|'
     r'regulacion de tension'),
    ('Celdas y alimentadores', 'número de alimentadores por SET sustentado (F-204)',
     r'celdas?|alimentadores'),
    ('Módulos estándar y costos', 'módulos estándar vigentes y valorización',
     r'modulos? estandar|valorizacion|costos? de inversion|base de datos de modulos|codigos? de modulo'),
    ('Obras de planes anteriores: reprogramación y retiro', 'numerales 5.7.2, 5.8.5 y 5.8.7 de la Norma Tarifas',
     r'reprogramacion|plan(es)? de inversion(es)? anterior|aprobad[oa]s? en el (pi|plan)|no (han sido )?ejecutad|'
     r'5\.7\.2|5\.8\.[567]|retiro de (los )?elementos'),
    ('Bajas de instalaciones', 'bajas identificadas y sustentadas (11.7)', r'\bbajas?\b(?! tension)|dar de baja'),
    ('Análisis integral del área y coordinación con titulares', 'toda el Área de Demanda, no solo lo propio',
     r'evaluacion integral|analisis integral|otr[oa]s (titulares|empresas|concesionari)|coordina\w+ con'),
    ('Plan de Transmisión y proyectos del COES', 'obras vinculantes del Plan de Transmisión (ITC)',
     r'\bitc\b|\bcoes\b|plan de transmision'),
    ('Titularidad, SST/SCT y remuneración', 'a quién corresponde y cómo se remunera la instalación',
     r'titularidad|remunerad|\bsct\b.{0,40}(corresponde|remuner)|asignacion de responsabilidad|libre negociacion'),
)
_REGLAS = tuple((n, re.compile(p)) for n, _, p in TEMAS)

#: «3.-», «3.», «3)», «Observación N° 3:» y, en los de 2012, «21.2 No se han…» sin punto tras el segundo nivel.
_NUM = re.compile(r'^\s*(?:observaci[oó]n\s+(?:n[°ºo.]*\s*)?)?(?:(\d{1,3}(?:\.\d{1,2}){0,3})\s*(?:[.)]\s*[-–]?|[-–:])\s*|'
                  r'(\d{1,3}(?:\.\d{1,2}){1,3})\s+(?=[A-ZÁÉÍÓÚÑ¿“"(]))(.*)$', re.I)
_INCISO = re.compile(r'^\s*([a-z])\s*[.)]\s*(.*)$')
_GENERALES = re.compile(r'^\s*(?:[IVX\d]+[.)]*-?\s*)?observaciones\s+(?:de\s+car[aá]cter\s+)?generales\b', re.I)
_ESPECIFICAS = re.compile(r'^\s*(?:[IVX\d]+[.)]*-?\s*)?observaciones\s+(?:de\s+car[aá]cter\s+)?espec[ií]ficas\b', re.I)
_RESPUESTA = re.compile(r'^\s*(?:respuesta|absoluci[oó]n|subsanaci[oó]n)(?:\s+(?:de|del)\s+[^:.]{2,40})?\s*[:.]?\s*$|'
                        r'^\s*respuesta(?:\s+(?:de|del)\s+[^:.]{2,40})?\s*:', re.I)
_ANALISIS = re.compile(r'^\s*(?:an[aá]lisis|comentarios?|evaluaci[oó]n|revisi[oó]n)(?:\s+(?:de|del)?\s*(?:osinergmin|la\s+gart|la\s+grt|'
                       r'regulador))?\s*(?::|\.?\s*$)', re.I)
#: En los cuadros de formatos de 2012: «F-102 Observación», «Revisión», «Conclusión».
_FORMATO = re.compile(r'^\s*(F\s?-?\s?\d{3})\s*observaci[oó]n(?:es)?\s*:?\s*$', re.I)
_CONCLUSION = re.compile(r'^\s*conclusi[oó]n(?:es)?\s*(?::|\.?\s*$)', re.I)
_ANEXO_ANALISIS = re.compile(r'^\W*(?:anexo\s+A\W+)?an[aá]lisis\s+de\s+(?:las?\s+)?(?:respuestas?|absoluci[oó]n(?:es)?|'
                             r'subsanaci[oó]n(?:es)?)\s+(?:de\s+(?:la\s+)?[\w .&-]{3,50}\s+)?(?:a|de)\s+(?:las?\s+)?'
                             r'observaciones|^\W*an[aá]lisis\s+de\s+las\s+respuestas\s+al\s+pedido\s+de\s+informaci[oó]n', re.I)
#: El título de otro anexo del informe; «Anexo L y la relación de bajas…» dentro de una respuesta no lo es.
_OTRO_ANEXO = re.compile(r'^\s*(?:Anexo|ANEXO)\s+[B-Z]\b\W*(?:$|[A-ZÁÉÍÓÚÑ][\wáéíóúñ]{3,})')
_NOMBRE = r'([A-ZÁÉÍÓÚÑ][\w.&/-]*(?:\s+(?:(?:de|del|y)\s+)?[A-ZÁÉÍÓÚÑ][\w.&/-]*){0,6})'
_EMPRESA = (
    re.compile(r'(?i:ESTUDIO|PROPUESTA(?:\s+(?:IN\w+|FINAL))?)\s+(?i:de\s+(?:la\s+empresa\s+)?)?' + _NOMBRE),
    re.compile(r'(?i:formulad[oa]s?\s+a\s+(?:la\s+empresa\s+)?)' + _NOMBRE),
    re.compile(r'(?i:presentad[oa]\s+por\s+(?:la\s+empresa\s+|el\s+|la\s+)?)' + _NOMBRE),
)
_SOCIEDAD = re.compile(r'\s+(?:OBSERVACIONES|referidas|REFERIDAS|correspondiente|en\s+relaci[oó]n|para\s+el|del?\s+[áa]rea)\b.*$|\s*\bS\.?\s?A\.?(?:\s?[AC]\.?)*(?:\s|$).*$|\s*[-–].*$|\.\s*$')
_PIE = re.compile(r'^\s*(?:p[aá]gina\s+\d+(\s+de\s+\d+)?|osinergmin|informe\s+n[°º].{0,40}|adjunto\s+del?\s+oficio.*|'
                  r'esta es una copia aut[eé]ntica.*|complementaria final del d\.?s.*|no aplica a notificaciones.*|'
                  r'ingresando el c[oó]digo.*|\d{1,3})\s*$', re.I)


def texto_plano(texto: str) -> str:
    t = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()
    return re.sub(r'\s+', ' ', t).lower()


def temas_de(texto: str) -> list[str]:
    """Los temas de una observación, por las palabras de ``TEMAS``; sin ninguno, «Sin clasificar»."""
    t = texto_plano(texto)
    return [n for n, r in _REGLAS if r.search(t)] or ['Sin clasificar']


def conclusion_de(texto: str) -> str:
    """La conclusión del regulador en una de ``CONCLUSIONES``, leída de su propio texto."""
    t = texto_plano(texto)
    if not re.search(r'subsanad|absuelt|levantad|superad', t):
        return 'sin conclusión'
    if re.search(r'parcial', t):
        return 'parcialmente subsanada'
    if re.search(r'\bno\b[^.]{0,60}(subsanad|absuelt|levantad|superad)', t):
        return 'no subsanada'
    return 'subsanada'


def renglones(paginas: Sequence[Mapping[str, Any]], conserva: Callable[[str], Any] | None = None) -> list[tuple[int, str]]:
    """Los renglones con su página, sin los encabezados ni pies que se repiten en el documento. ``conserva`` reconoce los que se
    repiten porque son marcas del texto («Análisis:»), no encabezados."""
    veces: Counter[str] = Counter()
    por_pagina = []
    for p in paginas:
        filas = [re.sub(r'\s+', ' ', r).strip() for r in str(p['texto']).splitlines()]
        filas = [r for r in filas if r]
        por_pagina.append((int(p['pagina']), filas))
        veces.update({re.sub(r'\d+', '#', r) for r in filas[:6] + filas[-6:]})
    tope = max(4, 0.25 * len(por_pagina))
    return [(n, r) for n, filas in por_pagina for r in filas
            if not _PIE.match(r) and (veces[re.sub(r'\d+', '#', r)] < tope or conserva and conserva(r))]


def _cabeceras(filas: Sequence[tuple[int, str]]) -> dict[int, str]:
    """Los renglones que abren el análisis de una empresa («Análisis de las Respuestas… formuladas al ESTUDIO X»)."""
    out = {}
    for i, (_, r) in enumerate(filas):
        if not re.match(r'^\W*(?:anexo\s+A\W+)?an[aá]lisis\b', r, re.I) or '...' in r:
            continue
        titulo = [r]
        for _, x in filas[i + 1:i + 5]:
            if _GENERALES.match(x) or _ESPECIFICAS.match(x) or _NUM.match(x) or '...' in x or re.match(r'^\s*(?:anexo|el|an[aá]lisis|dado)\b', x, re.I):
                break
            titulo.append(x)
        entero = ' '.join(titulo)
        if _ANEXO_ANALISIS.match(entero) and (empresa := _empresa_en(entero)):
            out[i] = empresa
    return out


def _marca(r: str) -> str:
    """El campo que abre el renglón («respuesta», «analisis», «texto_conclusion»), aunque el PDF parta la palabra."""
    for t in (r, r.replace(' ', '')) if len(r) < 40 else (r,):
        if _RESPUESTA.match(t):
            return 'respuesta'
        if _ANALISIS.match(t):
            return 'analisis'
        if _CONCLUSION.match(t):
            return 'texto_conclusion'
    return ''


def _empresa_en(texto: str) -> str:
    for r in _EMPRESA:
        m = r.search(texto)
        if m:
            nombre = _SOCIEDAD.sub('', m.group(1)).strip(' .”"')
            if len(nombre) > 2 and not re.match(r'(?:an[aá]lisis|final|inicial|que|formulad|observacion)\b', nombre, re.I):
                return nombre.upper()
    return ''


def _sigue(nuevo: tuple[int, ...], ultimo: tuple[int, ...] | None) -> bool:
    """¿``nuevo`` continúa la lista? El que sigue en su nivel, el primero de un nivel más hondo o el que sigue de uno de
    los de arriba. Se admite que falte uno (el número perdido en el PDF), no más."""
    if ultimo is None:
        return all(x == 1 for x in nuevo) or (len(nuevo) == 1 and nuevo[0] == 2)
    k = next((i for i, (a, b) in enumerate(zip(nuevo, ultimo)) if a != b), None)
    if k is None:
        return len(nuevo) > len(ultimo) and all(x == 1 for x in nuevo[len(ultimo):])
    return 0 < nuevo[k] - ultimo[k] <= 2 and all(x == 1 for x in nuevo[k + 1:])


def extraer(paginas: Sequence[Mapping[str, Any]], fuente: Mapping[str, str]) -> list[dict[str, Any]]:
    """Las observaciones de un documento (oficio o informe técnico), cada una con su página.

    ``fuente``: ``documento``, ``periodo`` y, si se saben, ``area`` y ``empresa`` (la del oficio)."""
    filas = renglones(paginas)
    cabeceras = _cabeceras(filas) if fuente.get('clase', 'informe' if len(paginas) > 25 else 'oficio') == 'informe' else {}
    base = {'periodo': fuente.get('periodo', ''), 'area': fuente.get('area', ''),
            'documento': fuente.get('documento', '')}
    if cabeceras:
        out = _del_informe(filas, cabeceras)
    elif fuente.get('clase') == 'informe':
        return []  # un informe sin análisis de respuestas no tiene observaciones que leer: lo dice la lista de fuentes
    else:
        empresa = str(fuente.get('empresa') or '') or _empresa_en(' '.join(r for _, r in filas[:40]))
        out = _del_oficio(filas, empresa)
    for o in out:
        o['temas'] = temas_de(f"{o['apartado']} {o['observacion']}")
    return [{**base, **o} for o in out if len(o['observacion']) >= 25]


def _nueva(empresa: str, alcance: str, apartado: str, numero: str, texto: str, pagina: int) -> dict[str, Any]:
    return {'empresa': empresa, 'numero': numero, 'alcance': alcance, 'apartado': apartado, 'observacion': texto,
            'respuesta': '', 'analisis': '', 'texto_conclusion': '', 'conclusion': 'sin conclusión', 'pagina': pagina}


def _alcance_en(r: str) -> str:
    if len(r) >= 90:
        return ''
    return 'general' if _GENERALES.match(r) else 'específica' if _ESPECIFICAS.match(r) else ''


_LISTA = re.compile(r'^\W*(?:(?:anexo\s+\S+\s*)?observaciones\b(?!.*(?:\.{4}|\bfueron\b|\bhan\b))|informe de observaciones)', re.I)


def _del_oficio(filas: Sequence[tuple[int, str]], empresa: str) -> list[dict[str, Any]]:
    """El anexo del oficio: la numeración separa las observaciones."""
    out: list[dict[str, Any]] = []
    alcance, apartado, ultimo = 'sin indicar', '', None
    # La lista empieza en su título. Antes va la carta («2) … Es grato dirigirnos a usted»), y una memoria o un plano de la
    # empresa no lo tiene: sus apartados numerados no son observaciones de nadie.
    ini = next((i for i, (_, r) in enumerate(filas) if _alcance_en(r) or _LISTA.match(r)), None)
    for pag, r in filas[ini:] if ini is not None else ():
        if nuevo := _alcance_en(r):
            alcance, apartado = nuevo, ''
            ultimo = None
            continue
        m = _NUM.match(r)
        numero = tuple(int(x) for x in (m.group(1) or m.group(2)).split('.')) if m else None
        if numero and _sigue(numero, ultimo):
            ultimo = numero
            out.append(_nueva(empresa, alcance, apartado, m.group(1) or m.group(2), m.group(3), pag))
        elif ultimo is None:
            apartado = r if len(r) < 120 else apartado
        elif re.match(r'^sobre\s+(?:el|la|los|las)\b', r, re.I) and len(r) < 90:
            apartado = r
        else:
            out[-1]['observacion'] = f"{out[-1]['observacion']} {r}".strip()
    return out


def _del_informe(filas: Sequence[tuple[int, str]], cabeceras: Mapping[int, str]) -> list[dict[str, Any]]:
    """El análisis de respuestas del informe técnico: cada observación es lo que hay entre la conclusión de la anterior
    y su propia «Respuesta». La numeración cambia de un informe a otro (y los incisos a, b… llevan su propia respuesta);
    ese orden de campos, no."""
    out: list[dict[str, Any]] = []
    empresa, alcance, dentro, campo, padre = '', 'sin indicar', False, 'bloque', ''
    bloque: list[tuple[int, str]] = []
    actual: dict[str, Any] | None = None

    def abrir() -> dict[str, Any]:
        nonlocal bloque, padre
        numero, titulos, inicio = '', [], 0
        for k, (_, r) in enumerate(bloque):
            m = _NUM.match(r) or _INCISO.match(r)
            if not m:
                continue
            previo = ' '.join(x for _, x in bloque[inicio:k])
            if len(previo) > 160 and numero:
                break
            if previo:
                titulos.append(previo)
            inciso = _NUM.match(r) is None
            numero = f'{padre} {m.group(1)})'.strip() if inciso else (m.group(1) or m.group(2))
            padre = padre if inciso else numero
            inicio = k
        texto = ' '.join(r for _, r in bloque[inicio:])
        m = _NUM.match(texto) if numero else None
        nueva = _nueva(empresa, alcance, ' / '.join(titulos)[-240:], numero, (m.group(3) if m else texto).strip(),
                       bloque[inicio][0] if bloque else 0)
        bloque = []
        out.append(nueva)
        return nueva

    def concluida(t: str, sigue: str) -> bool:
        """La fórmula ya está dicha y el renglón siguiente empieza otra cosa (muchas de 2016 acaban sin punto)."""
        return bool(re.search(r'(subsanad|absuelt|levantad|superad|aceptad|procede)', texto_plano(t).replace(' ', ''))
                    and (t.rstrip().endswith('.') or re.match(r'\s*(?:\d|[A-ZÁÉÍÓÚÑ])', sigue)))

    for i, (pag, r) in enumerate(filas):
        if i in cabeceras:
            empresa, alcance, dentro, campo, padre, bloque, actual = cabeceras[i], 'sin indicar', True, 'bloque', '', [], None
            continue
        if dentro and _OTRO_ANEXO.match(r) and len(r) < 160:
            dentro, actual = False, None
        if not dentro:
            continue
        if nuevo := _alcance_en(r):
            alcance, campo, bloque, actual, padre = nuevo, 'bloque', [], None, ''
            continue
        if m := _FORMATO.match(r):
            campo, bloque, actual = 'bloque', [(pag, f'{m.group(1)}. Formato {m.group(1)}:')], None
            continue
        marca = _marca(r)
        if marca and campo == 'texto_conclusion' and marca != 'texto_conclusion':
            # La conclusión no cerró con una fórmula conocida: termina en su primer punto y lo demás es la siguiente.
            corte = next((k for k, (_, x) in enumerate(bloque) if x.endswith('.')), 0) + 1
            actual['texto_conclusion'] = ' '.join(x for _, x in bloque[:corte])
            campo, bloque, actual = 'bloque', bloque[corte:], None
        if marca == 'respuesta':
            if campo != 'bloque' and actual is not None:
                # La anterior no trae conclusión: su observación siguiente quedó al final del análisis. No se adivina
                # dónde empieza; se corta en el último renglón numerado que haya.
                corte = next((k for k in range(len(bloque) - 1, -1, -1) if _NUM.match(bloque[k][1])), None)
                if corte is None:
                    actual[campo] = f'{actual[campo]} {r}'.strip()
                    continue
                cola = ' '.join(x for _, x in bloque[corte:])
                actual[campo] = actual[campo].removesuffix(cola).strip()
                bloque = bloque[corte:]
            actual, campo, r = abrir(), 'respuesta', r.partition(':')[2]
        elif marca == 'analisis' and campo in ('bloque', 'respuesta'):
            if campo == 'bloque':
                actual = abrir()
            campo, bloque, r = 'analisis', [], r.partition(':')[2]
        elif marca == 'texto_conclusion' and (actual is not None or bloque):
            if actual is None or campo == 'bloque':
                actual = abrir()
            campo, bloque, r = 'texto_conclusion', [], r.partition(':')[2]
        elif campo == 'texto_conclusion' and (concluida(actual['texto_conclusion'], r) or len(actual['texto_conclusion']) > 900):
            campo, bloque, actual = 'bloque', [], None
        if not r.strip():
            continue
        if campo == 'bloque':
            bloque.append((pag, r.strip()))
        else:
            actual[campo] = f'{actual[campo]} {r.strip()}'.strip()
            if campo in ('analisis', 'texto_conclusion'):
                bloque.append((pag, r.strip()))
    for o in out:
        o['conclusion'] = conclusion_de(o['texto_conclusion'] or o['analisis'][-300:])
    return out


def conclusiones_en(paginas: Sequence[Mapping[str, Any]]) -> int:
    """Cuántas conclusiones trae el análisis de respuestas del documento: las que ``extraer`` tiene que devolver."""
    filas, dentro, n = renglones(paginas), False, 0
    cabeceras = _cabeceras(filas)
    for i, (_, r) in enumerate(filas):
        dentro = i in cabeceras or (dentro and not (_OTRO_ANEXO.match(r) and len(r) < 160))
        n += dentro and _marca(r) == 'texto_conclusion'
    return n


def consolidar(observaciones: Iterable[Mapping[str, Any]],
               reglas: Sequence[tuple[str, str, str]] = TEMAS) -> dict[str, list[dict[str, Any]]]:
    """Lo que se repite: por tema, en cuántos periodos y a cuántas empresas, y por empresa, qué temas reincide.

    Una empresa reincide en un tema si se le observó en dos o más periodos. Cada empresa y periodo cuenta una vez por
    tema, aunque el documento traiga varias observaciones de lo mismo o el oficio y el informe repitan la misma."""
    por_tema: dict[str, dict[str, Any]] = {}
    por_empresa: dict[tuple[str, str], dict[str, Any]] = {}
    for o in observaciones:
        for t in o['temas']:
            f = por_tema.setdefault(t, {'empresas': set(), 'periodos': defaultdict(set), 'n': 0, 'c': Counter()})
            f['n'] += 1
            f['empresas'].add(o['empresa'])
            f['periodos'][o['periodo']].add(o['empresa'])
            f['c'][o['conclusion']] += 1
            e = por_empresa.setdefault((o['empresa'], t), {'periodos': set(), 'n': 0, 'c': Counter()})
            e['periodos'].add(o['periodo'])
            e['n'] += 1
            e['c'][o['conclusion']] += 1
    pide = {n: q for n, q, _ in reglas}
    temas = [{'tema': t, 'exige': pide.get(t, ''), 'observaciones': f['n'], 'empresas': len(f['empresas']),
              'periodos': {p: len(v) for p, v in sorted(f['periodos'].items())}, 'conclusiones': dict(f['c']),
              'reinciden': sorted(e for (e, u), x in por_empresa.items() if u == t and len(x['periodos']) > 1)}
             for t, f in por_tema.items()]
    temas.sort(key=lambda x: (-len(x['periodos']), -x['empresas'], -x['observaciones'], x['tema']))
    empresas = [{'empresa': e, 'tema': t, 'periodos': sorted(x['periodos']), 'observaciones': x['n'],
                 'conclusiones': dict(x['c'])} for (e, t), x in por_empresa.items()]
    empresas.sort(key=lambda x: (x['empresa'], -len(x['periodos']), -x['observaciones'], x['tema']))
    return {'temas': temas, 'empresas': empresas}


def empresa_unica(nombre: str, siglas: Sequence[Mapping[str, str]]) -> str:
    """La sigla de la empresa si ``siglas`` (``[{'alias': 'A|B', 'sigla': 'X'}]``) la conoce; si no, su nombre leído.

    Una misma empresa cambia de razón social entre un plan y otro: sin esto, no se vería que reincide."""
    def llano(x: str) -> str:
        return re.sub(r'[^a-z0-9]', '', texto_plano(x))
    n = llano(nombre)
    for s in siglas:
        if n and n in {llano(a) for a in [*s['alias'].split('|'), s['sigla']]}:
            return s['sigla']
    return nombre


def sin_repetir(observaciones: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Las observaciones para contar: si el informe técnico trae las de una empresa y periodo, su oficio es la misma lista
    sin respuesta ni conclusión, y no se cuenta otra vez."""
    todas = list(observaciones)
    con_informe = {(o['empresa'], o['periodo']) for o in todas if o['conclusion'] != 'sin conclusión'}
    return [o for o in todas if o['conclusion'] != 'sin conclusión' or (o['empresa'], o['periodo']) not in con_informe
            or o.get('clase') == 'informe']


def escribir_libro(destino: str | Path, observaciones: Sequence[Mapping[str, Any]],
                   fuentes: Sequence[Mapping[str, Any]],
                   reglas: Sequence[tuple[str, str, str]] = TEMAS) -> dict[str, Any]:
    """El archivo unido: lo que se repite, lo de cada empresa, todas las observaciones, las fuentes y la regla de cada
    tema; a su lado, el ``.jsonl`` con las que cuentan, para el dataset del entrenamiento (116:RF-62)."""
    from ...dominio.util import publicar_duradero
    from .libro_historico import escribir_hojas

    cuenta = sin_repetir(observaciones)
    c = consolidar(cuenta, reglas)
    periodos = sorted({o['periodo'] for o in cuenta})

    def pct(d: Mapping[str, int], *k: str) -> float | None:
        con = sum(v for x, v in d.items() if x != 'sin conclusión')
        return round(100.0 * sum(d.get(x, 0) for x in k) / con, 1) if con else None
    mal = ('no subsanada', 'parcialmente subsanada')
    orden = sorted(observaciones, key=lambda o: (o['periodo'], o['area'], o['empresa'], o['documento'], o['pagina']))
    escribir_hojas(Path(destino), [
        ('Lo que se repite', 'Cada tema, a cuántas empresas se les observó en cada periodo y quiénes reinciden (dos periodos '
         'o más). Una observación puede tener más de un tema.',
         ['Tema', 'Qué exige la norma', 'Periodos', 'Empresas', 'Observaciones', '% que no quedó subsanado',
          *[f'Empresas {p}' for p in periodos], 'Reinciden'],
         [[t['tema'], t['exige'], len(t['periodos']), t['empresas'], t['observaciones'], pct(t['conclusiones'], *mal),
           *[t['periodos'].get(p, 0) for p in periodos], ', '.join(t['reinciden'])] for t in c['temas']],
         [42, 48, 9, 9, 13, 14, *[12] * len(periodos), 80]),
        ('Por empresa', 'Los temas observados a cada empresa, primero los que más periodos se repiten.',
         ['Empresa', 'Tema', 'Reincide', 'Periodos', 'Observaciones', 'Subsanadas', 'Parcialmente', 'No subsanadas',
          'Sin conclusión'],
         [[e['empresa'], e['tema'], 'sí' if len(e['periodos']) > 1 else '', ', '.join(e['periodos']), e['observaciones'],
           *[e['conclusiones'].get(k, 0) for k in CONCLUSIONES]] for e in c['empresas']],
         [16, 48, 9, 40, 13, 11, 12, 13, 13]),
        ('Observaciones', 'Todas, con su documento y su página.',
         ['Periodo', 'Área', 'Empresa', 'N.º', 'Alcance', 'Apartado', 'Temas', 'Observación', 'Respuesta de la empresa',
          'Análisis del regulador', 'Conclusión', 'Documento', 'Página'],
         [[o['periodo'], o['area'], o['empresa'], o['numero'], o['alcance'], o['apartado'], '; '.join(o['temas']),
           o['observacion'], o['respuesta'], o['analisis'], o['conclusion'], o['documento'], o['pagina']] for o in orden],
         [11, 6, 14, 8, 11, 30, 34, 90, 60, 60, 18, 38, 7]),
        ('Fuentes', 'Los documentos leídos: cuántas conclusiones trae cada uno y cuántas se extrajeron. Un documento que no se '
         'leyó, o que no se halló publicado, dice por qué.',
         ['Periodo', 'Área', 'Empresa', 'Documento', 'Páginas', 'Observaciones', 'Conclusiones del documento',
          'Conclusiones extraídas', 'Resultado'],
         [[f.get(k, '') for k in ('periodo', 'area', 'empresa', 'documento', 'paginas', 'observaciones', 'conclusiones',
                                  'extraidas', 'resultado')] for f in fuentes], [11, 6, 14, 48, 9, 13, 14, 13, 70]),
        ('Regla de cada tema', 'Las palabras (sin tildes) por las que una observación entra en cada tema.',
         ['Tema', 'Qué exige la norma', 'Palabras'], [[n, q, p] for n, q, p in reglas], [48, 52, 120])])
    publicar_duradero(Path(destino).with_suffix('.jsonl'),
                      ''.join(json.dumps(dict(o), ensure_ascii=False, sort_keys=True) + '\n' for o in cuenta))
    return {'libro': str(destino), 'observaciones': len(cuenta), 'periodos': periodos, 'fuentes': len(fuentes),
            'temas': [(t['tema'], len(t['periodos']), t['empresas'], t['observaciones']) for t in c['temas']]}

"""Lo que el regulador observó a cada estudio de costos del VAD y cómo quedó, leído de sus informes de absolución (116:RF-67).

Usuario, 2026-12-24: «asimismo debe ser para VAD: todo lo que se hizo en PIT se debería hacer con el VAD». El lector del PIT
no sirve aquí: sigue la numeración, y en el VAD la mitad de los informes no numera sus observaciones y la otra reinicia la
cuenta en cada apartado. Lo que todos repiten es el orden de las partes: la observación, lo que debe hacer la empresa
(«Resultados»), a veces su respuesta, el análisis y una conclusión que dice «absuelta», «parcialmente absuelta» o «no
absuelta». Una observación empieza en su encabezado o, sin él, donde acabó la conclusión anterior.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from ..pit.observaciones_historicas import conclusion_de, renglones, texto_plano

__all__ = ['TEMAS', 'es_absolucion', 'extraer', 'periodo_de', 'temas_de']

#: Tema → (qué pide el regulador, palabras que lo reconocen en el texto sin tildes y en minúsculas).
TEMAS: tuple[tuple[str, str, str], ...] = (
    ('Información contable y formatos', 'formatos de ingresos y costos conciliados con la contabilidad',
     r'a-?\s?formato|formatos? [ivx]+\b|contab|estados? (de resultados|financieros?)|naturaleza y destino|conciliaci'),
    ('Trazabilidad y vínculos de los cálculos', 'archivos con fórmulas, vinculados y con su origen',
     r'trazab|vinculad|formulad[oa]s?\b|pegad|autocontenid|editable|hojas? de calculo'),
    ('Sustento documental ausente', 'cada valor con el documento que lo prueba',
     r'(sin|falta de|no (ha |se |cuenta con )?(presenta|adjunta|remit|inclu|sustent)\w*) .{0,80}(sustent|document|informacion)|'
     r'debidamente sustentad|sin (el )?sustento|facturas?|cotizacion'),
    ('Costos unitarios y SICODI', 'costos estándar de inversión según el SICODI', r'sicodi|costos? (unitarios?|estandar)|armados?|materiales'),
    ('Mano de obra, equipos y rendimientos', 'recursos, tiempos y precios de cada actividad',
     r'mano de obra|cuadrilla|rendimiento|transporte y equipos|tiempos? de (ejecucion|traslado)'),
    ('Tecnología adaptada y optimización de la red', 'análisis técnico-económico de la red modelo',
     r'tecnologia adaptada|optimizaci|red (modelo|ideal)|tipo de red|seccion(es)? (optima|economica)|cadista'),
    ('VNR de instalaciones eléctricas', 'valorización y metrados de la red', r'\bvnr\b(?! no electric)|metrad|valor nuevo de reemplazo'),
    ('VNR no eléctrico', 'terrenos, edificios, vehículos y sistemas', r'no electric|edifici|terrenos|vehiculos|\bine\b'),
    ('Costos de operación y mantenimiento', 'actividades, frecuencias y costos eficientes',
     r'operacion y mantenimiento|\bcoym\b|\boym\b|mantenimiento (preventivo|correctivo)|frecuencias? de'),
    ('Personal, organización y costos indirectos', 'plantilla, remuneraciones y gastos de gestión',
     r'organigrama|personal propio|remuneraci|salari|costos? indirectos?|gastos? generales|gestion comercial|servicios de terceros|supervision'),
    ('Pérdidas de energía', 'balance y pérdidas técnicas y comerciales', r'perdidas'),
    ('Balance, demanda y caracterización de la carga', 'factores, muestras y curvas de carga',
     r'balance de energia|caracterizacion de la carga|factor(es)? de (carga|coincidencia|contribucion)|curvas? (de carga|representativ)|'
     r'muestra|nhubt|clientes binomios'),
    ('Zonificación y densidad de carga', 'zonas por densidad de carga y su información geográfica',
     r'zonific|densidad(es)? de carga|cuadricula|georreferenc|zonas? de mercado|\bgis\b'),
    ('Calidad de servicio y confiabilidad', 'SAIDI, SAIFI y protección de la red',
     r'saidi|saifi|calidad (de|del) (servicio|suministro|producto)|confiabilidad|equipos? de proteccion|interrupcion'),
    ('Innovación tecnológica y medición inteligente', 'proyectos con su costo y beneficio',
     r'innovacion tecnologica|medicion inteligente|medidores? inteligente|\bsmi\b|eficiencia energetica'),
    ('Alumbrado público', 'parque, consumo y costos del alumbrado', r'alumbrado'),
    ('Cumplimiento de los términos de referencia', 'contenido que piden los Términos VAD',
     r'(no (cumple|se ajusta)|incumpl)\w* .{0,60}terminos|anexo n?[°º ]* ?\d+ de los terminos'),
)
_REGLAS = tuple((n, re.compile(p)) for n, _, p in TEMAS)

_CABEZA = re.compile(r'^\W*observaci[oó]n\s*(?:n\s?[°º.o]*\s*)?(\d{1,3})\b\s*(?:[:.–-]|$)', re.I)
_PIDE = re.compile(r'^\W*resultados?\s*:?\s*$', re.I)
_RESPUESTA = re.compile(r'^\W*respuesta(?:\s+(?:de|del)\s+[^:.]{2,40})?\s*:?\s*$', re.I)
_ANALISIS = re.compile(r'^\W*an[aá]lisis(?:\s+(?:de|del)\s+(?:la\s+)?(?:absoluci[oó]n|respuesta|osinergmin|regulador))?\s*:?\s*$', re.I)
_CIERRE = re.compile(r'^\W*(?:resultados?\s+(?:de\s+la\s+absoluci[oó]n|del\s+an[aá]lisis)|conclusi[oó]n(?:es)?)\s*(?::\s*(.*)|\.?\s*)$', re.I)
_INDICE = re.compile(r'\.{5}|_{5}')
_ABSUELTA = re.compile(r'absuel|subsan|levantad|no levant')
_TITULO = re.compile(r'^\W*(?:\d+(?:\.\d+)+\.?|[IVX]+\.)\s+\S')


def temas_de(texto: str) -> list[str]:
    """Los temas de una observación, por las palabras de ``TEMAS``; sin ninguno, «Sin clasificar»."""
    t = texto_plano(texto)
    return [n for n, r in _REGLAS if r.search(t)] or ['Sin clasificar']


def periodo_de(paginas: Sequence[Mapping[str, Any]]) -> str:
    """El periodo del estudio, que sus primeras páginas nombran más veces («VAD 2026-2030»). La ruta no basta: el
    proceso lleva dos, el de cada grupo de empresas."""
    dichos = re.findall(r'\b(20\d\d)\s*[-–]\s*(20\d\d)\b', ' '.join(str(p['texto']) for p in paginas[:6]))
    cuatro = [f'{a}-{b}' for a, b in dichos if int(b) - int(a) == 4]
    return max(dict.fromkeys(cuatro), key=cuatro.count) if cuatro else ''


def es_absolucion(paginas: Sequence[Mapping[str, Any]]) -> bool:
    """Un informe de absolución analiza y concluye muchas veces; un oficio, una carta o un índice, no."""
    filas = [x for p in paginas for x in str(p['texto']).splitlines()]
    return sum(bool(_ANALISIS.match(x)) for x in filas) >= 3 and sum(bool(_ABSUELTA.search(x.lower())) for x in filas) >= 3


def _marca(r: str) -> bool:
    return any(p.match(r) for p in (_CABEZA, _PIDE, _RESPUESTA, _ANALISIS, _CIERRE)) or bool(_ABSUELTA.search(texto_plano(r)))


def _frase(texto: str) -> str:
    """La primera frase que dice cómo quedó: detrás suele venir qué parte se absolvió y qué parte no."""
    for f in re.split(r'(?<=[a-z)])\s*\.\s+(?=[A-ZÁÉÍÓÚ])', texto):
        if _ABSUELTA.search(texto_plano(f)):
            return f
    return ''


def _conclusion(texto: str) -> str:
    t = re.sub(r'\bna ha\b', 'no ha', texto_plano(texto))                       # errata de uno de los informes
    if re.search(r'\bno\s+(absuelve|subsana|levanta|(ha\s+)?subsano|absolvio)', t):
        return 'no subsanada'
    return conclusion_de(t)


def extraer(paginas: Sequence[Mapping[str, Any]], fuente: Mapping[str, str]) -> list[dict[str, Any]]:
    """Las observaciones del informe con lo que pide, la respuesta, el análisis, la conclusión y su página."""
    if not es_absolucion(paginas):
        return []
    out: list[dict[str, Any]] = []
    actual: dict[str, Any] | None = None
    previo: list[tuple[int, str]] = []                    # lo leído desde la última conclusión: la observación sin encabezado
    parte, apartado = 'observacion', ''

    def nueva(numero: str, filas: Sequence[tuple[int, str]], pagina: int) -> dict[str, Any]:
        o = {'numero': numero, 'pagina': filas[0][0] if filas else pagina, 'apartado': apartado,
             'observacion': [r for _, r in filas], 'respuesta': [], 'analisis': [], 'cierre': []}
        out.append(o)
        return o

    for pagina, r in renglones(paginas, _marca):
        if _INDICE.search(r):
            continue
        if m := _CABEZA.match(r):
            actual, parte, previo = nueva(m[1], [(pagina, r)], pagina), 'observacion', []
            continue
        if m := _CIERRE.match(r):
            if actual is not None and (parte == 'analisis' or actual['analisis']):
                parte = 'cierre'
                if m[1]:
                    actual['cierre'].append(m[1])
            continue
        abre = 'respuesta' if _RESPUESTA.match(r) else 'analisis' if _ANALISIS.match(r) else ''
        if abre:
            cerrada = actual is None or parte == 'cierre' and actual['cierre']
            if cerrada:
                actual, previo = nueva('', previo, pagina), []
            parte = abre
            continue
        if parte == 'cierre' and actual is not None:
            hecho = _frase(' '.join(actual['cierre']) + ' ')
            if _TITULO.match(r) and hecho:
                apartado = r
            if hecho and re.search(r'[.:]\s*$', actual['cierre'][-1]) or _TITULO.match(r) and hecho:
                previo.append((pagina, r))
            else:
                actual['cierre'].append(r)
            continue
        if actual is None:
            if _TITULO.match(r):
                apartado, previo = r, []
            previo.append((pagina, r))
        elif not (parte == 'observacion' and _PIDE.match(r)):
            actual[parte].append(r)

    listo = []
    for o in out:
        obs, analisis, cierre = (' '.join(o[k]).strip() for k in ('observacion', 'analisis', 'cierre'))
        if not analisis and not cierre:
            continue                                       # un encabezado citado dentro de otro texto
        frase = _frase(cierre) or _frase(analisis)
        listo.append({**fuente, 'numero': o['numero'], 'alcance': 'específica', 'apartado': o['apartado'], 'pagina': o['pagina'],
                      'observacion': obs, 'respuesta': ' '.join(o['respuesta']).strip(), 'analisis': analisis,
                      'texto_conclusion': frase, 'conclusion': _conclusion(frase) if frase else 'sin conclusión',
                      'temas': temas_de(f"{o['apartado']} {obs}")})
    return listo

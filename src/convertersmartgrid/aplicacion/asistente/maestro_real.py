"""Etiquetas del maestro sobre textos reales del operador, fuera de git (spec 068).

El currículo decía «ejecuta el flujo de potencia» y el operador escribe «has el flujo de...»: el
candidato se quedó en el 51 % de la prueba sellada. Los textos reales están en el almacén local, nunca
aquí (P9), y este módulo solo los lee, los valida y dice cuándo un texto es la misma frase que otro.

Son plata de un solo maestro: enseñan al alumno, pero no son órdenes humanas ni cuentan para 027:RF-19.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import hashlib
import json
from pathlib import Path
import random
import re
from typing import Any

from .sinteticos import CORTESIAS, Ejemplo, normalizar
from .tareas import TAREAS

CALIDAD = 'silver_maestro_texto_real'
#: Por debajo el maestro duda: la etiqueta se ofrece al operador, pero no enseña al modelo.
CONFIANZA_MINIMA = .7
NINGUNA = 'ninguna'
SUBCARPETA = 'maestro_real'


def _etiquetas(raiz: Path | str) -> Path:
    """065:RF-29: las etiquetas del maestro: ``datasets/maestro_real`` con el almacén del asistente, o dentro de
    ``raiz`` si es otra carpeta (una copia, una prueba)."""
    from ...dominio.runtime_paths import ruta_vecina

    return ruta_vecina(Path(raiz), ('_asistente',), ('_asistente', SUBCARPETA, 'etiquetas.jsonl'))
#: Parte de los mensajes «ninguna» que no entrena y mide el rechazo (069:RF-11).
PORCENTAJE_RESERVADO = 30

_SIN_PALABRA = re.compile(r'[^\w]+')
_PALABRA = re.compile(r'\w+')

#: Sustituciones vistas en los mensajes reales del operador (2026-11-02): palabras que se le cruzan.
_FRECUENTES: dict[str, tuple[str, ...]] = {
    'haz': ('has', 'as', 'hax'), 'hazme': ('hasme', 'asme'), 'hay': ('ay',), 'hacer': ('ahcer', 'hcer'), 'hace': ('ahce',),
    'que': ('q', 'qe', 'qeu', 'uqe'), 'por': ('pro',), 'para': ('pra', 'apra', 'par'), 'los': ('lso',), 'las': ('lsa', 'als'),
    'del': ('dle',), 'con': ('cno',), 'una': ('uan',), 'como': ('cmo', 'coo', 'comso'), 'de': ('d',), 'el': ('le',), 'la': ('al', 'lña'),
    'ahora': ('aora', 'ahroa', 'ahoar', 'haora'), 'archivo': ('arachivo', 'archvio', 'arhivo', 'achivo', 'arcahivo'),
    'electrico': ('eletrico', 'electirco', 'elecrtico'), 'alimentador': ('alimnetador', 'aliemntador', 'alimentadro', 'aliematdor', 'alimetador'),
    'alimentadores': ('aliematdores', 'alimnetadores', 'alimentadroes', 'alimetadores', 'aleimatdores'),
    'calibra': ('calbra', 'caliba', 'caliabra'), 'calibracion': ('calibarcion', 'caliabracion', 'calaibracion'),
    'recalibra': ('recalibar',), 'proyecto': ('proyeto', 'poryecto', 'proyecot', 'poeyecto', 'proeycto'), 'proyectos': ('proyectso', 'poryectos', 'proyetos'),
    'sistema': ('sitema', 'sistem', 'sisitema', 'sisetam', 'sietam', 'siteam', 'sisteam'),
    'informe': ('infrome', 'infome', 'inforem', 'infmore', 'infmroe', 'indorme'), 'mediciones': ('mediones', 'medicones', 'medioens'),
    'corre': ('core', 'corer'), 'carga': ('crga', 'cagra', 'carag', 'caraga', 'crag'), 'cargas': ('crgas', 'cagras', 'carags', 'caragas'), 'nueva': ('neuva',),
    'nuevas': ('neuvas',), 'nuevo': ('neuvo',), 'nuevos': ('neuvso',), 'revisa': ('reivsa', 'revsia', 'ervsia'), 'entrena': ('entren', 'enterna', 'enetrna'),
    'ejecuta': ('ejecta', 'ejcuta', 'ejecuat', 'jecuta'), 'estudio': ('etudio', 'esutdio', 'estusio'), 'estudios': ('etudios', 'esutdios', 'estusios', 'estsuio'),
    'flujo': ('fluj', 'fljo'), 'digsilent': ('disgsilent', 'digslient', 'digsielnt', 'digsielent', 'disgsielent'), 'todos': ('tdos', 'tdoso'), 'todo': ('tdo',),
    'verifica': ('verfica', 'verfiac', 'verifca', 'vericar'), 'corrige': ('corrije', 'corrgi', 'corrgie', 'corije'), 'completa': ('comeplta', 'compelta', 'comeplat'),
    'actualiza': ('actauliza', 'actuliza', 'cataulizar'), 'implementa': ('implemeta', 'impmeneta', 'impemeta'), 'tension': ('tesnion', 'tesion', 'tensiosn', 'tsnsion'),
    'conversion': ('conevrsion', 'coenversion', 'covnersion'), 'esta': ('esat', 'etsa'), 'este': ('eset', 'etse'), 'datos': ('datso', 'adtso', 'dtos'),
    'obras': ('obars', 'orbas'), 'bancos': ('bancso',), 'transferencia': ('tranferencia', 'transfrencia', 'tranfrencia'), 'seccion': ('secion', 'seccino', 'secieon'),
    'prueba': ('preuba', 'prueab'), 'pruebas': ('preubas', 'prubeas', 'peubas'), 'avance': ('avnace',), 'optimiza': ('optmiza',), 'optimizacion': ('optmizacion',),
    'factibilidad': ('factbilidad', 'factibilida'), 'caso': ('cso', 'acso'), 'simula': ('simaula',), 'gemelo': ('egemelo',),
}
_VECINAS = {'a': 'sq', 'e': 'wr', 'i': 'uo', 'o': 'ip', 'u': 'yi', 's': 'ad', 'r': 'et', 'n': 'bm', 't': 'ry', 'l': 'kñ',
            'c': 'xs', 'z': 's', 'v': 'b', 'b': 'v'}


def clave_texto(texto: str) -> str:
    """El texto sin tildes, mayúsculas, signos ni espacios de más: lo mismo para el modelo."""
    return ' '.join(_SIN_PALABRA.sub(' ', normalizar(str(texto))).split())


def firma_familia(texto: str, datos: Sequence) -> str:
    """La frase con sus datos enmascarados y sin cortesías: «convierte AB101» es «convierte CD202»."""
    trozos, cursor = [], 0
    for a, b, tipo in sorted((tuple(d) for d in datos), key=lambda d: d[0]):
        trozos += [clave_texto(texto[cursor:a]), f'dato{tipo}']
        cursor = b
    trozos.append(clave_texto(texto[cursor:]))
    firma = ' '.join(t for t in trozos if t)
    # Las cortesías las pone el generador al azar: sin quitarlas, una familia pasaría por otra.
    for cortesia in CORTESIAS:
        if firma.startswith(cortesia + ' '):
            return firma[len(cortesia) + 1:]
    return firma


def datos_a_spans(texto: str, datos: Mapping[str, Sequence[str]]) -> list[list]:
    """Cada valor con su posición en el texto; un valor que no está es un dato inventado."""
    base, spans = normalizar(texto), []
    for tipo, valores in sorted((datos or {}).items()):
        for valor in valores:
            buscado, desde = normalizar(str(valor)), 0
            while True:
                i = base.find(buscado, desde) if buscado else -1
                if i < 0:
                    raise ValueError(f'dato ausente del texto: {tipo}')
                if not any(a < i + len(buscado) and i < b for a, b, _t in spans):
                    break
                desde = i + 1
            spans.append([i, i + len(buscado), tipo])
    return sorted(spans)


def leer_etiquetas(raiz: Path | str | None = None, *, minimo: float = CONFIANZA_MINIMA) -> tuple[list[dict[str, Any]], Counter]:
    """Las etiquetas válidas con ``confianza >= minimo`` y la cuenta de lo que se apartó, y por qué."""
    if raiz is None:
        from . import almacen
        raiz = almacen.raiz()
    ruta = _etiquetas(raiz)
    filas, cuenta = [], Counter()
    if not ruta.is_file():
        return filas, cuenta
    for linea in ruta.read_text(encoding='utf-8').splitlines():
        if not linea.strip():
            continue
        try:
            f = json.loads(linea)
            texto, tarea, confianza = str(f['texto']), f['tarea'], float(f['confianza'])
        except (ValueError, KeyError, TypeError):
            cuenta['ilegibles'] += 1
            continue
        if f.get('quality') != CALIDAD:
            # Este fichero es plata: un «gold_human» aquí sería confirmar en nombre del operador.
            cuenta['rechazadas_calidad'] += 1
        elif tarea == NINGUNA:
            cuenta['ninguna'] += 1
        elif tarea not in TAREAS:
            cuenta['rechazadas_tarea'] += 1
        else:
            admitidos = {d.tipo for d in TAREAS[tarea].datos}
            datos = f.get('datos') or {}
            try:
                if not set(datos) <= admitidos:
                    raise ValueError('tipo ajeno a la tarea')
                spans = datos_a_spans(texto, datos)
            except (ValueError, TypeError, AttributeError):
                cuenta['rechazadas_datos'] += 1
                continue
            if confianza < CONFIANZA_MINIMA:
                cuenta['dudosas'] += 1
            if confianza >= minimo:
                cuenta['validas'] += confianza >= CONFIANZA_MINIMA
                filas.append({**f, 'texto': texto, 'spans': spans})
    return filas, cuenta


#: 027:RF-82: el origen de las etiquetas por votos del maestro (``etiquetas_maestro``, 027:RF-64) en el corpus integral.
ORIGEN_VOTOS = 'etiquetas_maestro'


def etiquetas_de_votos(filas: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], Counter]:
    """027:RF-82: las etiquetas por votos del maestro (027:RF-64) como plata del corpus integral, con su origen y su
    peso: la tarea más votada, y la fracción de votos que la eligió como confianza. Con menos de ``CONFIANZA_MINIMA``
    de acuerdo el corpus las aparta, como las de ``leer_etiquetas`` (027:RF-57).

    Hasta el 08-12 solo las leía ``--destilar``, la vía antigua, que no pone modelos en uso (070:RF-63): no entraban en
    el corpus que va a Colab y lo que el maestro dejó votado no enseñaba a ningún modelo en uso. Las de Ollama no se
    guardan (se piden en cada entrenamiento de esa vía) y no entran."""
    salida, cuenta = [], Counter()
    for f in filas:
        texto = str(f.get('texto') or '')
        votos = [str(v) for v in (f.get('votos') or ()) if v]
        if not texto.strip() or not votos:
            cuenta['sin_votos'] += 1
            continue
        tarea, n = Counter(votos).most_common(1)[0]
        if tarea not in TAREAS:
            cuenta['ajenas'] += 1
            continue
        datos = {str(tipo): [str(v) for v in (vs if isinstance(vs, list) else [vs])]
                 for tipo, vs in dict(f.get('datos') or {}).items()}
        try:
            if not set(datos) <= {d.tipo for d in TAREAS[tarea].datos}:
                raise ValueError('tipo ajeno a la tarea')
            spans = datos_a_spans(texto, datos)
        except (ValueError, TypeError, AttributeError):
            cuenta['rechazadas_datos'] += 1
            continue
        salida.append({'texto': texto, 'tarea': tarea, 'confianza': n / len(votos), 'datos': datos, 'spans': spans,
                       'maestro': str(f.get('maestro') or 'claude'), 'origen': ORIGEN_VOTOS, 'quality': CALIDAD})
        cuenta['validas'] += n / len(votos) >= CONFIANZA_MINIMA
    return salida, cuenta


def leer_ninguna(raiz: Path | str | None = None) -> tuple[list[str], list[str]]:
    """Los mensajes que el maestro leyó y no son una orden: los de entrenar y los reservados (069:RF-10, RF-11).

    El reparto sale del hash del texto normalizado: no depende del orden ni de cuántos haya, y dos
    formas del mismo mensaje caen del mismo lado.
    """
    if raiz is None:
        from . import almacen
        raiz = almacen.raiz()
    ruta = _etiquetas(raiz)
    if not ruta.is_file():
        return [], []
    unicos: dict[str, str] = {}
    for linea in ruta.read_text(encoding='utf-8').splitlines():
        try:
            f = json.loads(linea)
        except ValueError:
            continue
        if isinstance(f, dict) and f.get('tarea') == NINGUNA and f.get('quality') == CALIDAD and str(f.get('texto') or '').strip():
            unicos.setdefault(clave_texto(f['texto']), str(f['texto']))
    entrenar, reservados = [], []
    for clave in sorted(unicos):
        cubeta = int(hashlib.sha256(f'ninguna-rechazo-v1:{clave}'.encode('utf-8')).hexdigest()[:8], 16) % 100
        (reservados if cubeta < PORCENTAJE_RESERVADO else entrenar).append(unicos[clave])
    return entrenar, reservados


def _errata(palabra: str, rnd: random.Random, prob: float) -> str:
    if rnd.random() >= prob:
        return palabra
    frecuentes = _FRECUENTES.get(normalizar(palabra))
    if frecuentes and rnd.random() < .7:
        return rnd.choice(frecuentes)
    if len(palabra) < 4:
        return palabra
    i = rnd.randrange(1, len(palabra) - 1)
    op = rnd.randrange(4)
    if op == 0:
        return palabra[:i] + palabra[i + 1:]                                   # se come una letra
    if op == 1:
        return palabra[:i] + palabra[i] + palabra[i:]                          # dobla una tecla
    if op == 2 and i + 1 < len(palabra):
        return palabra[:i] + palabra[i + 1] + palabra[i] + palabra[i + 2:]     # cruza dos letras
    vecina = _VECINAS.get(palabra[i].lower())
    return palabra[:i] + rnd.choice(vecina) + palabra[i + 1:] if vecina else palabra[:i] + palabra[i + 1:]


def _corrimientos(trozo: str, rnd: random.Random, prob: float) -> str:
    """El espacio corrido de los mensajes reales: «d etension», «s epeuden», «loq ue»."""
    letras = list(trozo)
    for i in range(1, len(letras) - 1):
        if letras[i] == ' ' and letras[i - 1] != ' ' and letras[i + 1] != ' ' and rnd.random() < prob:
            letras[i], letras[i + 1] = letras[i + 1], letras[i]
    return ''.join(letras)


def con_erratas(ejemplo: Ejemplo, rnd: random.Random, prob: float = .3) -> Ejemplo:
    """Una variante con las erratas del operador; los datos quedan intactos, en su nuevo sitio.

    No se toca ``sinteticos._ruido``: de él sale la huella de las 200 órdenes fijas (027:RF-65).
    """
    def alterado(trozo: str) -> str:
        return _corrimientos(_PALABRA.sub(lambda m: _errata(m.group(), rnd, prob), trozo), rnd, prob / 6)

    texto, datos, cursor = '', [], 0
    for a, b, tipo in sorted(ejemplo.datos, key=lambda d: d[0]):
        texto += alterado(ejemplo.texto[cursor:a])
        datos.append((len(texto), len(texto) + b - a, tipo))
        texto += ejemplo.texto[a:b]
        cursor = b
    texto += alterado(ejemplo.texto[cursor:])
    return Ejemplo(texto, ejemplo.tarea, datos)

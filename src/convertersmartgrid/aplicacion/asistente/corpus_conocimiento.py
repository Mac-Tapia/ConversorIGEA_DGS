"""El corpus de conocimiento del asistente para la H100 de Colab: normas y estudios elaborados (072:RF-89 a RF-101).

Usuario, 2026-12-06: «el RAG va a entrenar con la biblioteca de normas, CAPEX, SICODI, con PIT ya elaborado, con PIDE
ya elaborado, con las obras ya propuestas, con todo eso ya entrenar», «el RAG debe conocer toda la metodología y normas
de PIDE, PIT, VAD y VNR» y «debe construir el dataset con todo lo que te pedí para entrenar el RAG de forma completa
con H100». Hasta hoy el único corpus de lenguaje que salía a Colab era el de redacción (072:RF-50), con fragmentos de
entregables de otra empresa y las cifras ocultas: el modelo aprendía la forma, nunca la norma ni el estudio. Este
corpus es otro tipo (``conocimiento_planeamiento``), con su propio prompt y sus propias puertas:

* la base es la biblioteca normativa entera, sin recortar: cada regla con su norma, numeral, valor, cita literal y
  vigencia; cada norma con su ficha; la metodología de cada entregable con la cita de cada paso (RF-89, RF-90);
* encima, los estudios que el conversor ya elaboró, como pares «datos → sección» (RF-91), con seudónimos para lo de la
  distribuidora (RF-92); sin una de las siete fuentes, no sale y dice cuál (RF-93);
* limpieza con la cuenta de cada regla (RF-94), tokenizado con el tokenizador de la base fijada (RF-95), particiones
  estratificadas sin casi duplicados entre ellas (RF-96), el examen de la metodología aparte (RF-97), y el informe de
  calidad de ``calidad_dataset_rag`` como puerta (RF-99). Mismos datos, mismo corpus byte a byte (RF-98).

Los estudios llegan ya leídos (``adaptadores/estudios_elaborados``): esta capa no abre ficheros de la web.
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import json
import os
import re
import shutil
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ...dominio.registro_normativo import Norma, Regla, RegistroNormativo
from ...dominio.util import write_json_atomic

TIPO_CORPUS = 'conocimiento_planeamiento'
SCHEMA = 1
#: 072:RF-93: las siete fuentes que fijó el usuario el 2026-12-06; sin una, el paquete no sale.
FUENTES = ('normas', 'capex', 'sicodi', 'pit', 'pide', 'obras', 'modulos_pit')
#: 113:RF-134: fuentes que entran si están y no bloquean si faltan: los factores de frenaje de la supervisión del PIT de
#: todas las distribuidoras (116:RF-18), con su empresa bajo seudónimo y su corte.
FUENTES_OPCIONALES = ('supervision_pit', 'expedientes_regulatorios', 'historia_planes')
#: 116:RF-40: el nombre de cada entregable en la pregunta de un documento de los expedientes del corpus.
_ENTREGABLE_DOCUMENTO = {'pit': 'PIT', 'vad': 'VAD', 'pide': 'PIDE', 'vnr': 'VNR'}
#: 072:RF-93: las cuatro normas que la biblioteca tiene que dar.
NORMAS = ('PIDE', 'PIT', 'VAD', 'VNR')
#: 072:RF-95: el perfil del prompt, con su tope en ``llm_destilacion.MAX_TOKENS_PERFIL``.
PERFIL_PROMPT = 'conocimiento_planeamiento'
#: 072:RF-95: tokens por ejemplo, con el prompt de sistema y la plantilla de chat. La cita literal más larga de la
#: biblioteca tiene 2 701 caracteres y la ficha de una norma con 193 reglas pasa de 30 000: con 2 048 (el tope del
#: alumno de órdenes) habría que partir casi todo. 8 192 caben en la H100 de 80 GiB con margen: Qwen3-4B en NF4 con
#: LoRA de rango 8, lote 1 y puntos de control de gradiente no llega a 30 GiB a esa longitud, y el modelo admite un
#: contexto mucho mayor. Lo que no cabe se parte por párrafos (RF-95), no se recorta.
MAX_TOKENS = 8192
#: 072:RF-94: una respuesta con menos de 20 caracteres o 4 palabras no es una sección ni una regla: es un rótulo suelto.
MIN_CARACTERES = 20
MIN_PALABRAS = 4
#: 072:RF-96: el reparto de los grupos de cada estrato (fuente y norma) y su semilla.
SEMILLA = 20261206
FRACCION_VALIDACION = 0.1
FRACCION_PRUEBA = 0.1
#: 072:RF-97: el examen aprueba si cita bien la norma y el numeral en el 80 % de las preguntas: una de cada cinco mal
#: ya obliga a revisar cada cita del asistente, y entonces no ayuda.
UMBRAL_EXAMEN = 0.8
PARTES_COLAB = ('entrenamiento', 'validacion')
PARTES_LOCALES = ('prueba',)
SISTEMA = ('Eres el asistente de planeamiento de ConverterSmartGrid. Respondes en español sobre la metodología y las '
           'normas del PIDE, el PIT, el VAD y el VNR, y redactas las secciones de los estudios con los datos que te dan. '
           'Citas siempre la norma y su numeral tal como están en la biblioteca normativa, con su vigencia; no inventas '
           'cifras: usas las de los datos. Los nombres de la distribuidora llegan con seudónimo (‹clase-código›) y los '
           'conservas así.')
_TIPO_DE_ESTUDIO = {'pit': 'estudio del PIT', 'modulos_pit': 'estudio del PIT (módulo estándar de una obra)',
                    'pide': 'estudio del PIDE', 'obras': 'estudio de obras propuestas por la escalera',
                    'capex': 'estudio con costos del CAPEX', 'sicodi': 'VNR con los costos del SICODI'}
_NORMA_DE_ESTUDIO = {'pit': 'PIT', 'modulos_pit': 'PIT', 'pide': 'PIDE', 'obras': 'PIDE', 'capex': 'PIDE',
                     'sicodi': 'VNR'}
#: Los tipos de ejemplo de la biblioteca: la regla y la metodología siempre entrenan (RF-96); la ficha de la norma, no.
SIEMPRE_ENTRENA = ('regla', 'metodologia')
#: 072:RF-19, RF-102: de dónde sale cada ejemplo y qué enseña. Lo de otra empresa (los antecedentes) enseña la forma y
#: la aplicación de la metodología, nunca sus cifras como verdad de nuestra red: va dicho al empezar su pregunta, para
#: que el modelo lo aprenda con el ejemplo, y en su campo ``uso``.
USOS = {'propio': '',
        'forma': '[Antecedente de otra empresa: enseña la redacción, el formato y la aplicación de la metodología; sus '
                 'cifras no son de nuestra red.]',
        'norma': '[De la biblioteca normativa: lo aprobado por el regulador.]'}


class CorpusConocimientoError(ValueError):
    """El corpus no puede salir; ``faltan`` dice qué fuentes o normas faltan y ``motivos``, el resto."""

    def __init__(self, mensaje: str, *, faltan: Sequence[str] = (), motivos: Sequence[str] = ()) -> None:
        super().__init__(mensaje)
        self.faltan = list(faltan)
        self.motivos = list(motivos)


def _huella(valor: Any) -> str:
    from ..evaluacion_modelos import huella
    return huella(valor)


# ------------------------------------------------------------------------------------- 072:RF-89, RF-90: la biblioteca
def norma_de_clave(clave: str) -> str | None:
    """La norma (PIDE, PIT, VAD o VNR) a la que pertenece una regla por su clave; ``None`` si es de otra materia.

    La clave es la de la biblioteca: ``vinculo.pide.*`` y ``vad.pide.*`` son del PIDE aunque empiecen por otro
    entregable (el DL 1208 y el anexo de los TdR del VAD), ``vinculo.vnr_vad.*`` es del VNR y el Manual de Costos
    (``manual_costos.*``) es del estudio de costos del VAD. Lo demás se busca en los aspectos de la metodología.
    """
    from ...dominio.metodologia_entregables import ASPECTOS
    partes = clave.split('.')
    if 'pide' in partes[:3]:
        return 'PIDE'
    if partes[0] == 'pit':
        return 'PIT'
    if partes[0] == 'vnr' or (partes[0] == 'vinculo' and len(partes) > 1 and partes[1].startswith('vnr')):
        return 'VNR'
    if partes[0] in ('vad', 'manual_costos') or (partes[0] == 'vinculo' and len(partes) > 1
                                                  and partes[1].startswith('vad')):
        return 'VAD'
    for entregable in ('pit', 'pide', 'vad', 'vnr'):
        if clave in ASPECTOS[entregable].values():
            return entregable.upper()
    return None


def _valor(valor: Any) -> str:
    return valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, sort_keys=True)


def _legible(clave: str) -> str:
    return ' '.join(clave.split('.')[1:] or [clave]).replace('_', ' ')


def _vigencia(n: Norma) -> str:
    desde = f'vigente desde {n.vigencia_desde}' if n.vigencia_desde else 'sin fecha de inicio declarada'
    hasta = f' hasta {n.vigencia_hasta} inclusive' if n.vigencia_hasta else ', sin fecha de fin'
    return f'estado jurídico {n.estado_juridico}; {desde}{hasta}'


def _cita(norma: str | None, n: Norma, r: Regla) -> list[str]:
    return [f'{norma}:{n.acto} {r.articulo_o_anexo}'.strip()] if norma else []


def _respuesta_regla(n: Norma, r: Regla) -> str:
    lineas = [f'{n.acto}, {r.articulo_o_anexo or "sin numeral"}: {r.clave} = {_valor(r.valor)}'
              + (f' {r.unidad}' if r.unidad else '') + '.',
              f'Norma: {n.titulo}. {_vigencia(n).capitalize()}.']
    if n.solo_referencia:
        lineas.append(f'Solo de referencia: {n.solo_referencia}; no obliga aunque esté vigente.')
    if r.cita_literal:
        sitio = ', '.join(x for x in (f'página {r.pagina}' if r.pagina else '',
                                      f'líneas {r.lineas}' if r.lineas else '') if x)
        lineas.append(f'Cita literal: «{r.cita_literal}»' + (f' ({sitio})' if sitio else '') + '.')
    for rotulo, valor in (('Interpretación', r.interpretacion), ('Aplicación en el conversor', r.aplicacion),
                          ('Entregable del TdR', r.entregable), ('Moneda', r.moneda)):
        if valor:
            lineas.append(f'{rotulo}: {valor}.')
    return '\n'.join(lineas)


def _procedimiento_de_la_norma(registro: RegistroNormativo, entregable: str, fecha: str | None) -> dict | None:
    """072:RF-90, RF-112; 107:RF-60: la metodología del PIDE y del PIT con los pasos de su propia norma, la misma
    respuesta que da el asistente. Las tarjetas del 2026-12-06 la escribieron por separado (``procedimiento_pide`` y
    ``corpus_normativo.procedimiento_de``) y el corpus seguía enseñando la secuencia escrita en el código. Sin la norma
    en la biblioteca, ``None``: sigue la metodología general con sus huecos."""
    if entregable == 'pide':
        from ..procedimiento_pide import ProcedimientoError, ejemplo_metodologia_pide
        try:
            return ejemplo_metodologia_pide(registro)
        except ProcedimientoError:  # la biblioteca no trae la norma del PIDE
            return None
    if entregable == 'pit':
        from .corpus_normativo import procedimiento_del_registro
        proc = procedimiento_del_registro(registro, 'pit', fecha)
        if not proc.get('existe'):
            return None
        acto = str(proc['fuente']).split('#', 1)[0].split(':', 1)[-1]
        citas = sorted({f'PIT:{acto} num. {n}' for e in proc['etapas'] for n in e['numerales']})
        return {'fuente': 'normas', 'norma': 'PIT', 'tipo': 'metodologia', 'forma': 'norma',
                'grupo': 'metodologia:pit', 'documento': 'metodologia:pit',
                'entrada': '¿Cómo se elabora el PIT según la normativa vigente? Cita la norma y el numeral de cada paso.',
                'salida': proc['respuesta'], 'citas': citas}
    return None


def ejemplos_normativos(registro: RegistroNormativo, fecha: str | None = None) -> tuple[list[dict], list[dict]]:
    """Los ejemplos de la biblioteca y las preguntas de su examen (072:RF-89, RF-90, RF-97).

    Por cada regla, la pregunta por lo que fija su norma y su numeral; por cada norma, su ficha con todos sus numerales;
    por cada entregable, su metodología paso a paso con la cita de cada paso y sus huecos. Nada se recorta: la cita
    literal va entera (lo largo se parte después, RF-95). El examen pregunta lo contrario de lo que se entrena (qué norma
    y qué numeral fijan el aspecto), y se queda en el equipo.
    """
    from ...dominio.metodologia_entregables import metodologia
    ejemplos: list[dict] = []
    examen: list[dict] = []
    for acto in sorted(registro.normas):
        n = registro.normas[acto]
        por_norma: dict[str, list[Regla]] = {}
        for r in sorted(n.reglas, key=lambda r: r.clave):
            norma = norma_de_clave(r.clave)
            por_norma.setdefault(norma or '', []).append(r)
            sobre = f'el {norma}' if norma else 'el planeamiento'
            ejemplos.append({'fuente': 'normas', 'norma': norma, 'tipo': 'regla', 'forma': 'norma',
                             'grupo': f'regla:{acto}#{r.clave}', 'documento': acto,
                             'entrada': f'Para {sobre}, ¿qué establece {acto}, {r.articulo_o_anexo or "sin numeral"}, '
                                        f'sobre «{_legible(r.clave)}» ({r.clave})?',
                             'salida': _respuesta_regla(n, r), 'citas': _cita(norma, n, r)})
            examen.append({'grupo': f'regla:{acto}#{r.clave}', 'norma': norma, 'acto': acto,
                           'numeral': r.articulo_o_anexo, 'clave': r.clave,
                           'pregunta': f'¿Qué norma y qué numeral fijan «{_legible(r.clave)}» ({r.clave}) para {sobre}, '
                                       'y con qué valor?'})
        normas_de = sorted(k for k in por_norma if k)
        lineas = [f'{acto}: {n.titulo}.', f'{_vigencia(n).capitalize()}.']
        for rotulo, valor in (('Publicada', n.fecha_publicacion), ('Fuente oficial', n.url),
                              ('Modifica', ', '.join(n.modifica)), ('Modificada por', ', '.join(n.modificada_por)),
                              ('Solo de referencia', n.solo_referencia), ('Nota', n.nota)):
            if valor:
                lineas.append(f'{rotulo}: {valor}.')
        if n.reglas:
            lineas.append('Numerales que usa el conversor:')
            lineas += [f'- {r.articulo_o_anexo or "sin numeral"}: {r.clave} = {_valor(r.valor)}'
                       + (f' {r.unidad}' if r.unidad else '') for r in sorted(n.reglas, key=lambda r: r.clave)]
        else:
            lineas.append('La biblioteca no transcribe numerales de esta norma.')
        ejemplos.append({'fuente': 'normas', 'norma': normas_de[0] if len(normas_de) == 1 else None, 'tipo': 'norma',
                         'forma': 'norma', 'grupo': f'norma:{acto}', 'documento': acto,
                         'entrada': f'¿Qué es {acto}, desde cuándo rige y qué numerales suyos usa el conversor?',
                         'salida': '\n'.join(lineas),
                         'citas': [c for r in n.reglas for c in _cita(norma_de_clave(r.clave), n, r)]})
    for entregable in ('pide', 'pit', 'vad', 'vnr'):
        propio = _procedimiento_de_la_norma(registro, entregable, fecha)
        if propio is not None:
            ejemplos.append(propio)
            continue
        met = metodologia(registro, entregable, fecha)
        lineas, citas = [], []
        for paso in met.secuencia:
            usadas = [met.reglas[a] for a in paso.aspectos if a in met.reglas]
            detalle = '; '.join(f'{c.aspecto}: {c.acto}, {c.articulo} ({_valor(c.valor)})' for c in usadas)
            lineas.append(f'{paso.orden}. {paso.texto}' + (f' — {detalle}' if detalle else '') + '.')
            citas += [f'{entregable.upper()}:{c.acto} {c.articulo}'.strip() for c in usadas]
        for hueco in met.huecos:
            lineas.append(f'Sin regla en la biblioteca: {hueco}.')
        ejemplos.append({'fuente': 'normas', 'norma': entregable.upper(), 'tipo': 'metodologia', 'forma': 'norma',
                         'grupo': f'metodologia:{entregable}', 'documento': f'metodologia:{entregable}',
                         'entrada': f'¿Cómo se elabora el {entregable.upper()} según la normativa vigente? Cita la '
                                    'norma y el numeral de cada paso.',
                         'salida': '\n'.join(lineas), 'citas': sorted(set(citas))})
    return ejemplos, examen


def estudios_de_la_biblioteca(registro: RegistroNormativo) -> list[dict[str, Any]]:
    """072:RF-103: el PIT aprobado que trae la biblioteca normativa, como estudios: cada cuadro de elementos que una
    resolución agrega, reprograma, elimina o da de baja en un Área de Demanda (fuente ``pit``), y cada módulo estándar
    que una resolución corrige, con la regla de selección de módulos del conversor (fuente ``modulos_pit``).

    En el equipo no hay ningún PIT elaborado (2026-12-06): solo las resoluciones que lo aprueban. Nada se inventa: si la
    biblioteca no trae elementos ni módulos, no sale ningún registro y el corpus dice que la fuente falta (RF-93). Los
    titulares y las instalaciones van ya con huella en la biblioteca: no hay nombres que cambiar.
    """
    from .corpus_normativo import SELECCION_DE_MODULOS_PIT
    out: list[dict[str, Any]] = []
    modulos = 0
    for acto in sorted(registro.normas):
        n = registro.normas[acto]
        for r in sorted(n.reglas, key=lambda r: r.clave):
            v = r.valor if isinstance(r.valor, Mapping) else {}
            base = {'espacio': 'biblioteca', 'documento': acto, 'nombres': {}, 'uso': 'norma',
                    'citas': [f'PIT:{acto} {r.articulo_o_anexo}'.strip()]}
            if r.clave.endswith('.elementos') and isinstance(v.get('cuadros'), Mapping):
                for cuadro, filas in sorted(v['cuadros'].items()):
                    lineas = [f"{acto} ({n.titulo}), Área de Demanda {v.get('area')}, cuadro {cuadro} del informe "
                              f"{v.get('informe')}:"]
                    lineas += [f"- {f.get('elemento')} en {f.get('instalacion_tipo') or 'la instalación'} "
                               f"{f.get('instalacion_huella') or ''}, año {f.get('anio')}, titular {f.get('titular_huella')}"
                               for f in filas if isinstance(f, Mapping)]
                    out.append({**base, 'fuente': 'pit', 'tipo': 'pit', 'seccion': f'Área {v.get("area")} · {cuadro}',
                                'datos': {'area': v.get('area'), 'cuadro': cuadro, 'filas': filas},
                                'texto': '\n'.join(lineas), 'forma': 'ficha'})
            if v.get('modulo_registrado') or v.get('modulo_correcto'):
                modulos += 1
                out.append({**base, 'fuente': 'modulos_pit', 'tipo': 'modulos_pit',
                            'seccion': f"módulo de {v.get('elemento')}", 'datos': dict(v), 'forma': 'ficha',
                            'texto': f"{acto} corrige el módulo estándar de «{v.get('elemento')}» (sección {v.get('seccion')}"
                                     f" del informe {v.get('informe')}): estaba registrado como {v.get('modulo_registrado')}"
                                     f" y el correcto es {v.get('modulo_correcto')}, porque {v.get('motivo')}; la obra se "
                                     f"aprobó en {v.get('aprobada_en')}."})
    if modulos:
        out.append({'espacio': 'biblioteca', 'documento': 'metodologia:modulos_pit', 'nombres': {}, 'uso': 'norma',
                    'citas': [], 'fuente': 'modulos_pit', 'tipo': 'modulos_pit', 'forma': 'norma',
                    'seccion': 'selección de módulos estándar', 'datos': {'paso': 'costeo de las alternativas del PIT'},
                    'texto': SELECCION_DE_MODULOS_PIT})
    return out


def numerales_por_norma(registro: RegistroNormativo) -> dict[str, set[str]]:
    """Los numerales de cada norma de la biblioteca, para medir su cobertura en el corpus (RF-99)."""
    out: dict[str, set[str]] = {n: set() for n in NORMAS}
    for acto, n in registro.normas.items():
        for r in n.reglas:
            norma = norma_de_clave(r.clave)
            if norma:
                out[norma].update(_cita(norma, n, r))
    return out


# ------------------------------------------------------------------------------------- 072:RF-91, RF-92: los estudios
def seudonimo(nombre: str, clase: str, sal: bytes) -> str:
    """El mismo nombre da siempre el mismo seudónimo con la misma sal (la de 113:RF-23, que no sale del equipo)."""
    codigo = hmac.new(sal, f'{clase}:{nombre.casefold()}'.encode('utf-8'), hashlib.sha256).hexdigest()[:6]
    return f'‹{clase}-{codigo}›'


_TILDES = {'a': 'aáàä', 'e': 'eéèë', 'i': 'iíìï', 'o': 'oóòö', 'u': 'uúùü', 'n': 'nñ'}


def _patron_nombre(nombre: str) -> str:
    """El nombre como palabra entera, sin distinguir mayúsculas, tildes ni el número de espacios: «Ica» no casa con
    «técnica», y «San José» casa con «SAN  JOSE». Propio de este corpus: el de redacción (072:RF-64) admite además
    plurales y erratas del final, que aquí harían de «Pisco» un seudónimo dentro de «Piscos»."""
    partes = []
    for palabra in nombre.split():
        trozo = ''
        for c in palabra:
            base = _normal(c)
            trozo += f'[{_TILDES[base]}]' if base in _TILDES else re.escape(c)
        partes.append(trozo)
    if nombre.strip().isdigit():                           # 072:RF-197: «45» como nombre, no como parte de «45.1234»
        return r'(?<!\w)(?<!\d[.,/-])' + partes[0] + r'(?!\w)(?![.,/-]\d)'
    return r'(?<!\w)' + r'\s+'.join(partes) + r'(?!\w)'


@functools.lru_cache(maxsize=64)
def _patrones_en_cache(nombres: tuple[tuple[str, tuple[str, ...]], ...], sal: bytes) -> list:
    # Los miles de secciones de un mismo antecedente comparten sus nombres: se compilan una vez.
    return _patrones(dict(nombres), sal)


def _patrones(nombres: Mapping[str, Iterable[str]], sal: bytes) -> list[tuple[re.Pattern, str, str]]:
    pares = sorted({(str(n).strip(), c) for c, lista in nombres.items() for n in lista if str(n).strip()},
                   key=lambda p: (-len(p[0]), p[0]))
    return [(re.compile(_patron_nombre(n), re.IGNORECASE), seudonimo(n, c, sal), n) for n, c in pares]


def con_seudonimos(texto: str, patrones: Sequence[tuple[re.Pattern, str, str]]) -> str:
    for patron, cambio, _ in patrones:
        texto = patron.sub(cambio, texto)
    return texto


def nombres_a_la_vista(texto: str, patrones: Sequence[tuple[re.Pattern, str, str]]) -> list[str]:
    """Los nombres del catálogo que siguen en el texto (RF-92), como palabra entera o dentro de un código, fuera de los
    seudónimos: «Ica» no está en «técnica», «TAS01» sí está en «TAS011»."""
    from .calidad_dataset_rag import nombres_visibles
    return nombres_visibles(texto, [n for _, _, n in patrones])


@functools.lru_cache(maxsize=64)
def _claves_de_fichas(nombres: tuple[tuple[str, str], ...]) -> tuple[re.Pattern | None, tuple[tuple[str, str], ...]]:
    """Los nombres de una sola ficha en forma plana, el más largo antes, con su clase; y una expresión que los busca
    todos a la vez para descartar sin mirarlos uno a uno las fichas que no llevan ninguno."""
    from .calidad_dataset_rag import forma_plana
    claves = sorted({(' '.join(forma_plana(n).split()), c) for n, c in nombres}, key=lambda x: (-len(x[0]), x))
    claves = tuple((n, c) for n, c in claves if n and ' ' not in n)
    if not claves:
        return None, ()
    return re.compile('|'.join(re.escape(n) for n, _ in claves)), claves


def seudonimizar(texto: str, patrones: Sequence[tuple[re.Pattern, str, str]], sal: bytes) -> str:
    """072:RF-92: cada nombre con su seudónimo (:func:`con_seudonimos`, como palabra entera) y, después, cada código
    que lo lleva dentro con el suyo propio (``calidad_dataset_rag.ficha_con_nombre``).

    Hasta el 2026-12-06 solo se cambiaba la palabra entera, y la corrida real dejó 84 nombres a la vista dentro de
    códigos: «Obra_seccion_AL105», «TAS011» (otro alimentador, con «TAS01» dentro), «BAGUA010», «Quanda1», «SBE-S07».
    Cada código lleva su propio seudónimo, de la clase del nombre que contiene: «TAS011» y «TAS01» siguen distintos."""
    from .calidad_dataset_rag import FICHA, SEUDONIMO, ficha_con_nombre, forma_plana
    texto = con_seudonimos(texto, patrones)
    buscar, claves = _claves_de_fichas(tuple(sorted((n, cambio[1:-8]) for _, cambio, n in patrones)))
    if buscar is None:
        return texto

    def cambiar(m: re.Match) -> str:
        ficha = m.group(0)
        if not buscar.search(forma_plana(ficha)):
            return ficha
        for nombre, clase in claves:
            if ficha_con_nombre(ficha, nombre):
                return seudonimo(ficha, clase, sal)
        return ficha

    partes = SEUDONIMO.split(texto)
    puestos = SEUDONIMO.findall(texto)
    out = [FICHA.sub(cambiar, partes[0])]
    for puesto, parte in zip(puestos, partes[1:]):
        out += [puesto, FICHA.sub(cambiar, parte)]
    return ''.join(out)


#: 072:RF-194: los nombres que el conversor pone a cada barra, tramo y transformador; llevan el cliente o su medidor.
_ELEMENTO = re.compile(r'(?<![^\W_])(?:(?:NODE|SEC)_[\w.-]*\w|B_S[\w.-]*\w|[A-Z]+\d[\w-]*_BT|TR_(?!\d)[\w.-]*\w)')


def sin_tablas_por_elemento(valor: Any) -> Any:
    """072:RF-194: una tabla «elemento → cifra» queda en cuántos son y entre qué valores van: eso enseña, y sus claves son
    nombres de clientes. El 28-12 las tensiones por carga de la escalera llevaban personas y empresas al corpus."""
    if isinstance(valor, Mapping):
        cifras = [v for v in valor.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if cifras and len(cifras) == len(valor) and any(len(str(k)) > 4 and re.search('[A-Z]', str(k)) for k in valor):
            return {'elementos': len(cifras), 'minimo': min(cifras), 'maximo': max(cifras)}
        return {k: sin_tablas_por_elemento(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [sin_tablas_por_elemento(v) for v in valor]
    return valor


#: 072:RF-196: dónde está cada elemento: un punto WKT, un par longitud-latitud, uno UTM y los campos de un JSON.
_COORDENADAS = re.compile(
    r'\b(?:POINT|LINESTRING|POLYGON)[ \t]*Z?[ \t]*\([^\n]*?\)+|(?<![\w.,])-\d{1,3}[.,]\d{4,}[ \t]*[|,;]?[ \t]*-\d{1,2}[.,]\d{4,}(?!\w)'
    r'|(?<![\w.,])[1-9]\d{5}(?:[.,]\d+)?[ \t]*[|,;/ ][ \t]*[89]\d{6}(?:[.,]\d+)?(?!\w)'
    r'|(?i:"(?:lat|lon|latitud|longitud|este|norte|utm_[xyen])"[ \t]*:[ \t]*-?\d+(?:\.\d+)?)')
SIN_COORDENADAS = '(coordenadas)'
#: 072:RF-196: el código de un alimentador (letras y tres cifras), de un sistema eléctrico (SE o SR y cuatro) o de una SED o un
#: nodo (hasta tres letras y cinco a siete cifras). Un conductor o un armado del catálogo de costos lleva otra forma.
_CODIGOS_DE_RED = ((re.compile(r'(?<![\w‹.-])S[ER]\d{4}(?![\w›]|[.,]\d)'), 'sistema'),
                   (re.compile(r'(?<![\w‹.-])[A-Z]{2,4}\d{3}(?![\w›]|[.,]\d)'), 'alimentador'),
                   (re.compile(r'(?<![\w‹.-])[A-Z]{1,3}\d{5,7}(?![\w›]|[.,]\d)'), 'elemento'))


def _de_una_red(e: Mapping[str, Any]) -> bool:
    """Si el ejemplo habla de la red de alguien: un estudio que no es de la biblioteca ni del catálogo de costos."""
    return e.get('fuente') in _NORMA_DE_ESTUDIO and e.get('fuente') != 'sicodi' and e.get('uso') != 'norma'


def aplicar_seudonimos(e: Mapping[str, Any], sal: bytes) -> dict[str, Any]:
    """El ejemplo de un estudio con sus seudónimos (RF-92) y sus nombres originales en ``nombres_reales``, solo en
    memoria para la puerta; uno sin nombres (las normas) sale igual."""
    if e.get('fuente') in _NORMA_DE_ESTUDIO:                                                       # 072:RF-194
        e = {**e, **{k: _ELEMENTO.sub(lambda m: seudonimo(m[0], 'elemento', sal), str(e.get(k) or ''))
                     for k in ('entrada', 'salida')}}
    if _de_una_red(e):                                                                             # 072:RF-196
        # Las coordenadas, antes que los nombres: un alimentador «45» no debe caer dentro de una longitud.
        e = {**e, **{k: _COORDENADAS.sub(SIN_COORDENADAS, str(e.get(k) or '')) for k in ('entrada', 'salida')}}
    e = _con_nombres(e, sal)
    if _de_una_red(e):
        for patron, clase in _CODIGOS_DE_RED:
            e = {**e, **{k: patron.sub(lambda m, c=clase: seudonimo(m[0], c, sal), e[k]) for k in ('entrada', 'salida')}}
    return e


def _con_nombres(e: Mapping[str, Any], sal: bytes) -> dict[str, Any]:
    nombres = e.get('nombres_por_clase')
    if not nombres:
        return dict(e)
    patrones = _patrones_en_cache(tuple(sorted((c, tuple(v)) for c, v in nombres.items())), sal)
    return {**e, 'entrada': seudonimizar(str(e.get('entrada') or ''), patrones, sal),
            'salida': seudonimizar(str(e.get('salida') or ''), patrones, sal),
            'nombres_reales': sorted({n for _, _, n in patrones})}


#: 072:RF-191: lo que la portada de un informe rotula y su JSON no trae. El libro va hasta su extensión.
_ROTULOS = ((re.compile(r'(?m)^[ \t]*Empresa[ \t]*:[ \t]*(\S[^\n]{1,79}?)\.?[ \t]*$'), 'empresa'),
            (re.compile(r'(?m)^[ \t]*Proyecto de DIgSILENT[ \t]*:[ \t]*(\S[^\n]{1,119}?)\.?[ \t]*$'), 'proyecto'),
            (re.compile(r'(?mi)^[ \t]*CAPEX[ \t]*:[ \t]*(\S[^\n]{0,150}?\.(?:xls[xmb]?|csv|ods))\b'), 'libro'))


def nombres_rotulados(texto: str) -> dict[str, set[str]]:
    """072:RF-191: la empresa, el proyecto y el libro que el texto rotula («Empresa: …»), sin los que ya son seudónimo.

    El 2026-12-21 un espacio sin los datos de la empresa dejó su nombre, el del proyecto y el del libro en cuatro
    ejemplos que salían a Colab: la puerta solo busca los nombres que conoce, y esos no los conocía."""
    out: dict[str, set[str]] = {}
    for patron, clase in _ROTULOS:
        for m in patron.finditer(texto):
            if len(m[1]) >= 3 and '‹' not in m[1]:
                out.setdefault(clase, set()).add(m[1].strip())
    return out


_MAYUSCULA = r'[A-ZÁÉÍÓÚÜÑ][\wÁÉÍÓÚÜÑáéíóúüñ]*'
_PROPIO = (rf'{_MAYUSCULA}(?:[ \t]+(?:(?:de|del|la|las|los|el|DE|DEL|LA|LAS|LOS|EL)[ \t]+)*{_MAYUSCULA}){{0,3}}')
_TRAS_UN_LUGAR = re.compile(
    r'\b(?i:SETs?|S\.?E\.?T?\.?|subestaci[oó]n(?:es)?|centro de transformaci[oó]n|sistemas?(?:[ \t]+el[eé]ctricos?)?|sede|unidad de negocios?|localidad|'
    r'ciudad|provincia|distrito|departamento|regi[oó]n|zona|SER|C\.?[ \t]?[TH]\.?|central(?:[ \t]+(?:hidroel[eé]ctrica|t\S{1,2}?rmica))?)'
    r'(?:[ \t]+[AM]T/[AMB]T)?'                                              # 072:RF-196: «SET AT/MT Vallehondo»
    rf'(?:[ \t]+(?i:de[ \t]+la|del|de))?[ \t]+(?:\d{{1,3}}[ \t]+)?({_PROPIO})')
_RAZON_SOCIAL = re.compile(rf'({_PROPIO})[ \t]+(?:S\.?[ \t]?A\.?(?:[ \t]?[AC]\.?)?|S\.?[ \t]?R\.?[ \t]?L\.?|E\.?I\.?R\.?L\.?)(?!\w)')
#: 072:RF-196: el nombre que una tabla pone junto al código de su sistema eléctrico, y la lista que lo sigue.
_JUNTO_AL_SISTEMA = re.compile(r'\bS[ER]\d{4}[ \t]*\|[ \t]*([^|\n]{3,120})')
_PALABRA_PROPIA = re.compile(r'(?<![\w‹-])[A-ZÁÉÍÓÚÜÑ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{3,}(?![\w›])')
_COD_ALIMENTADOR = re.compile(r'(?i:\balimentador(?:es)?)[ \t]+([A-Z]{1,5}[-_ ]?\d{1,4})\b')
_ARTICULOS = frozenset({'de', 'del', 'la', 'las', 'los', 'el'})


def palabras_corrientes(textos: Iterable[str]) -> set[str]:
    """Las palabras que los textos escriben en minúscula al menos dos veces, sin tildes: esas no son un nombre propio."""
    from .calidad_dataset_rag import forma_plana
    veces = Counter(p for t in textos for p in re.findall(r'(?<!\w)[a-záéíóúüñ]{2,}(?!\w)', t))
    return {forma_plana(p) for p, n in veces.items() if n > 1} | _ARTICULOS


def _plano_en_palabras(texto: Any) -> set[str]:
    from .calidad_dataset_rag import forma_plana
    return {forma_plana(p) for p in re.findall(r'[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{4,}', str(texto or ''))}


def nombres_del_texto(texto: str, corrientes: set[str]) -> dict[str, set[str]]:
    """072:RF-193: los nombres propios que el texto pone tras «SET», «subestación», «sistema», «sede»…, la razón social antes
    de «S.A.» y los códigos de alimentador.

    El 2026-12-28 los informes de un antecedente dejaban su empresa 143 veces y unas 120 sedes y alimentadores a la vista: la
    configuración solo declaraba la sigla. «SET CONVENCIONAL» no es un nombre: «convencional» también va en minúscula."""
    from .calidad_dataset_rag import forma_plana

    def corriente(p: str) -> bool:
        return forma_plana(p) in corrientes or (len(p) < 4 and not any(c.isdigit() for c in p)) or p.isdigit()

    out: dict[str, set[str]] = {}
    lugares = [m[1] for m in _TRAS_UN_LUGAR.finditer(texto)]
    lugares += [n for m in _JUNTO_AL_SISTEMA.finditer(texto) for n in re.findall(_PROPIO, m[1])]     # 072:RF-196
    for lugar in lugares:
        partes = lugar.split()
        while partes and forma_plana(partes[-1]) in corrientes:
            partes.pop()
        while partes and forma_plana(partes[0]) in corrientes:        # «Nueva Lomaseca»: también se nombra «Lomaseca»
            partes.pop(0)
        if any(not corriente(p) for p in partes):
            out.setdefault('set', set()).add(' '.join(partes))
    for m in _RAZON_SOCIAL.finditer(texto):
        partes = re.split(r'(?i)[ \t]+de(?:l|[ \t]+la)?[ \t]+', m[1])[-1].split()
        while len(partes) > 2 and corriente(partes[0]):
            partes.pop(0)
        if len(partes) > 1 or (partes and not corriente(partes[0])):
            out.setdefault('empresa', set()).add(' '.join(partes))
    for m in _COD_ALIMENTADOR.finditer(texto):
        out.setdefault('alimentador', set()).add(m[1])
    return out


#: 072:RF-196: los métodos que llevan el nombre de su autor: enseñan la metodología y no nombran a nadie de la red.
METODOS = frozenset('jarque bera breusch pagan godfrey ljung durbin watson white dickey fuller phillips perron pearson spearman '
                    'holt winters monte carlo markov newton raphson gauss seidel weibull voronoi joule carson'.split())


#: 072:RF-196: términos del oficio, de la estadística y del Estado que un informe escribe solo con mayúscula, con sus siglas y las
#: columnas de los formatos: no nombran a la empresa, ni a un lugar, ni a un cliente.
TERMINOS = frozenset('''capex opex alim alime alimen aliment alimentador nomset kmred kmtroncal ctin sed seds set sets saidi saifi saidimt
saifimt saidip saifip saidibt saifibt average interruption interruptions frequency duration index system distribution distributed lag
autoregressive trend planning analysis smart grid grids geographic information scada bess lcoe van tir ardl sarima sarimax arima onan onaf
aaac acsr cable fuse line elmlne elmtr2 fose inei bcrp minem ceplan sicom sicodi vnrgis vnrinfo osinergmin osinerg ministerio mineria minas
consejo directivo supervisor supremo instituto decreto prioridad puntaje leyenda norte alterna fotovoltaico fotovoltaica renovable inversor
inversores paneles arreglos perimetrico topografico cableado excavacion mecanica suelos entubados caseta loza blando naranja anaranjado
semestral horometro inoperativo logaritmica polinomica bruto expectativas declaratoria certificacion levantamiento jefatura jefe
ingenieros modelar pebt pemt pemp ioarr prop tipico stipico dpto cant default point quinto decima fria'''.split())
#: 072:RF-198: lo que describe una obra o un equipo, con su cifra: «bancos 1×450 kvar», «sección … en 5 tramos».
_DESCRIBE_UNA_OBRA = re.compile(r'(?i)\d.*\b(?:kvar|km|kva|mva|tramos?)\b|\d[_ ]?kV|\d+[_ ]?A$|_FICHA$|^ninguna obra corrige|^la transferencia del operador')


def es_descripcion(nombre: str, vocabulario: set[str]) -> bool:
    """072:RF-198: si el campo «nombre» de un estudio no nombra a nadie: describe la obra o es una palabra corriente.

    El 2026-12-29 «Proyecto», título de una columna, salía 700 veces como seudónimo, y con él la obra elegida: lo que el corpus
    debe enseñar. Los códigos y los elementos que la descripción lleve dentro se cambian igual (RF-194, RF-196)."""
    from .calidad_dataset_rag import forma_plana
    return bool(_DESCRIBE_UNA_OBRA.search(nombre)) or (' ' not in nombre.strip() and forma_plana(nombre.strip()) in vocabulario)


def palabras_propias(texto: str, vocabulario: set[str]) -> set[str]:
    """072:RF-196: las palabras con mayúscula que nadie escribe en minúscula ni están en el vocabulario técnico.

    El 2026-12-29 quedaban a la vista generadoras, distritos y erratas («MOYOBMBA» de una sede ya cambiada): ningún rótulo los
    anuncia. Ante la duda se cambia: un tecnicismo de menos no enseña mal, y un nombre de más sale del equipo."""
    from .calidad_dataset_rag import forma_plana

    def conocida(p: str) -> bool:
        p = forma_plana(p)
        return any(f in vocabulario for f in (p, p + 's', p.removesuffix('s'), p.removesuffix('es')))
    return {p for p in _PALABRA_PROPIA.findall(texto) if not conocida(p)}


def ejemplos_de_estudios(registros: Iterable[Mapping[str, Any]], *, sal: bytes | None,
                         catalogo: Mapping[str, Iterable[str]] | None = None,
                         vocabulario: Iterable[str] | None = None) -> list[dict]:
    """Cada sección de un estudio elaborado como un par «datos → sección» (072:RF-91), con seudónimos si hay ``sal``.

    Sin ``sal`` (el índice local, RF-100) los nombres quedan. Con ella, cada nombre del registro y del catálogo se
    cambia por su seudónimo en los datos y en el texto, y el ejemplo lleva los nombres originales en
    ``nombres_reales`` solo en memoria, para que la puerta compruebe que ninguno quedó (RF-92); nunca se escriben.
    """
    out = []
    registros = list(registros)
    # 072:RF-191: lo rotulado en la portada vale para todas las secciones de su espacio.
    rotulados: dict[str, dict[str, set[str]]] = {}
    corrientes = palabras_corrientes(str(r.get('texto') or '') for r in registros)
    # 072:RF-196: con el vocabulario de las normas y el del catálogo de costos, lo que quede con mayúscula es un nombre.
    tecnico = None if vocabulario is None else corrientes | METODOS | TERMINOS | set(vocabulario) | {
        p for r in registros if r.get('fuente') == 'sicodi' or r.get('uso') == 'norma' for p in _plano_en_palabras(r.get('texto'))}
    for r in registros:
        # 072:RF-196: el título de la sección también sale, en el enunciado: «SISTEMA …» llevaba dos sedes el 29-12.
        texto = f"{r.get('texto') or ''}\n{r.get('seccion') or ''}"
        # 072:RF-193: ni la biblioteca (cuadros públicos, sus titulares ya en huella) ni el catálogo de costos («S.E. Monoposte»
        # es un armado) nombran la red de nadie.
        nombra = r.get('uso') != 'norma' and r.get('fuente') != 'sicodi'
        propios = nombres_del_texto(texto, corrientes) if nombra else {}
        if nombra and tecnico is not None and r.get('forma') == 'informe':
            propios = {**propios, 'nombre': palabras_propias(texto, tecnico)}
        for clase, lista in [*nombres_rotulados(texto).items(), *propios.items()]:
            rotulados.setdefault(str(r.get('espacio')), {}).setdefault(clase, set()).update(lista)
    # Y los códigos de la misma serie que un alimentador aprendido o declarado: «TAS11» en una tabla, sin la palabra al lado.
    # Los espacios propios son de la misma empresa y comparten sus series; los de cada antecedente son de otra.
    def de_quien(r: Mapping[str, Any]) -> str:
        return 'propios' if str(r.get('uso') or 'propio') == 'propio' else str(r.get('espacio'))

    series: dict[str, set[str]] = {}
    for r in registros:
        if r.get('uso') == 'norma':
            continue
        codigos = {*(r.get('nombres') or {}).get('alimentador', ()),
                   *(rotulados.get(str(r.get('espacio'))) or {}).get('alimentador', ())}
        for a in codigos:
            if m := re.fullmatch(r'([A-Z]{2,})[-_ ]?(\d{1,4})', str(a)):
                # Con dos letras se exige el mismo número de cifras: «PI103» sí, «PI 3» no.
                cifras = r'\d{1,4}' if len(m[1]) > 2 else rf'\d{{{len(m[2])}}}' if len(m[2]) > 2 else None
                if cifras:
                    series.setdefault(de_quien(r), set()).add(rf'{m[1]}[-_ ]?{cifras}')
    buscar = {q: re.compile(r'(?<![^\W_])(?:' + '|'.join(sorted(s)) + r')(?![^\W_])') for q, s in series.items()}
    for r in registros:
        if r.get('uso') != 'norma' and (serie := buscar.get(de_quien(r))) is not None:
            todo = f"{r.get('texto') or ''}\n{json.dumps(r.get('datos'), ensure_ascii=False, default=str)}"
            if hallados := serie.findall(todo):
                rotulados.setdefault(str(r.get('espacio')), {}).setdefault('alimentador', set()).update(hallados)
    for r in registros:
        fuente = str(r.get('fuente'))
        if fuente not in FUENTES or fuente == 'normas':
            continue
        nombres: dict[str, set[str]] = {}
        for origen in (r.get('nombres') or {}, catalogo or {}, rotulados.get(str(r.get('espacio'))) or {}):
            for clase, lista in origen.items():
                nombres.setdefault(str(clase), set()).update(str(n) for n in lista if str(n).strip() and not (
                    tecnico is not None and clase == 'nombre' and es_descripcion(str(n), tecnico)))
        datos = json.dumps(sin_tablas_por_elemento(r.get('datos')), ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)
        uso = str(r.get('uso') or 'propio')
        entrada = (USOS[uso] + ' ' if uso != 'propio' else '') + (
            f"Con estos datos del {_TIPO_DE_ESTUDIO[fuente]}, redacta su sección «{r.get('seccion')}»:\n{datos}")
        salida = str(r.get('texto') or '')
        grupo = f"{fuente}:{r.get('espacio')}:{r.get('documento')}"
        if r.get('forma') == 'informe':
            # 072:RF-96: cada sección de un informe es su grupo. Con el informe entero como uno solo, la corrida real del
            # 2026-12-06 repartió 894 / 684 / 398: dos informes del PIDE de cientos de secciones cayeron en validación y
            # prueba. Lo que dos secciones repitan lo cierra la puerta de casi duplicados (RF-99).
            grupo += f"#{r.get('seccion')}"
        e = {'fuente': fuente, 'norma': _NORMA_DE_ESTUDIO[fuente], 'tipo': fuente, 'forma': r.get('forma') or 'ficha',
             'grupo': grupo, 'documento': str(r.get('documento') or ''), 'citas': list(r.get('citas') or []),
             'uso': uso}
        # Los nombres por clase viajan con el ejemplo solo en memoria (``_para_escribir`` no los escribe): el corpus
        # pone los seudónimos después de limpiar (:func:`construir_corpus`).
        e.update(entrada=entrada, salida=salida, nombres_reales=[],
                 nombres_por_clase={c: sorted(v) for c, v in nombres.items() if v})
        out.append(aplicar_seudonimos(e, sal) if sal is not None else e)
    return out


# --------------------------------------------------------------------------------------------- 072:RF-94: la limpieza
_UNIDADES = {'kv': 'kV', 'kw': 'kW', 'kva': 'kVA', 'kvar': 'kVAr', 'kwh': 'kWh', 'mw': 'MW', 'mva': 'MVA',
             'mvar': 'MVAr', 'mwh': 'MWh', 'gwh': 'GWh'}
_UNIDAD = re.compile(r'(?<=[\d ])(kv|kw|kva|kvar|kwh|mw|mva|mvar|mwh|gwh)\b', re.IGNORECASE)
_DECIMAL_CON_UNIDAD = re.compile(r'(?<![\w.,])(\d+)\.(\d+)(?=\s?(?:kV|kW|kVA|kVAr|kWh|MW|MVA|MVAr|MWh|GWh|%)(?!\w))')
_SOLES = re.compile(r'S/\.?\s*(?=\d)')
_DOLARES = re.compile(r'(?:\bUSD\b\s*|\bUS\s\$\s*|U\.S\.\$\s*|\bUS\$\s*)(?=\d)')
_MOJIBAKE = re.compile(r'Ã[\x80-\xbf¡-ÿ]|Â[\x80-\xbf ¡-¿]|â€')
_PAGINA = re.compile(r'(?im)^[ \t]*p[áa]gina[ \t]+\d+(?:[ \t]+(?:de|/)[ \t]+\d+)?[ \t]*$')
_GUION_DE_LINEA = re.compile(r'(\w)-\n(\w)')


def _reparar(texto: str) -> str:
    """El UTF-8 leído como Latin-1 («Ã©» por «é»), deshecho si al deshacerlo quedan menos marcas."""
    for codificacion in ('cp1252', 'latin-1'):
        try:
            arreglado = texto.encode(codificacion).decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if len(_MOJIBAKE.findall(arreglado)) < len(_MOJIBAKE.findall(texto)):
            return arreglado
    return texto


def _ruido_ocr(linea: str) -> bool:
    """Una línea de símbolos sueltos («~~ |||  ..») que deja un OCR: menos del 30 % de letras o cifras."""
    s = linea.strip()
    return len(s) > 3 and sum(c.isalnum() for c in s) < 0.3 * len(s)


def _espacios(texto: str) -> str:
    texto = texto.replace(' ', ' ').replace('​', '').replace('\r\n', '\n').replace('\r', '\n')
    lineas = [re.sub(r'[ \t\f\v]+', ' ', x).strip() for x in texto.split('\n')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lineas)).strip()


def _cifras_y_unidades(texto: str) -> str:
    texto = _UNIDAD.sub(lambda m: _UNIDADES[m.group(1).lower()], texto)
    texto = _DECIMAL_CON_UNIDAD.sub(r'\1,\2', texto)
    texto = _SOLES.sub('S/ ', texto)
    return _DOLARES.sub('US$ ', texto)


def limpiar(ejemplos: list[dict]) -> tuple[list[dict], dict[str, int]]:
    """Los ejemplos limpios y la cuenta de lo que cambió o quitó cada regla (072:RF-94), en este orden:

    ``nfc`` (normalización Unicode), ``mojibake`` (UTF-8 leído como Latin-1), ``corruptos`` (quedan caracteres de
    reemplazo: fuera), ``ruido_ocr`` (líneas de símbolos y palabras partidas al final de línea), ``encabezados`` (las
    líneas de página y las que se repiten en tres secciones o más de un mismo informe Word, que son su encabezado o su
    pie), ``espacios``, ``cifras_y_unidades`` (coma decimal ante una unidad, kV, kW, kVA, MW, MVA, S/ y US$),
    ``vacios_o_cortos``, ``duplicados_exactos``. Los casi duplicados van aparte (:func:`casi_duplicados_agrupados`).
    """
    cuenta = Counter({k: 0 for k in ('nfc', 'mojibake', 'corruptos', 'ruido_ocr', 'encabezados', 'espacios',
                                     'cifras_y_unidades', 'vacios_o_cortos', 'duplicados_exactos')})
    vivos = []
    for e in ejemplos:
        e = dict(e)
        descartar = False
        for campo in ('entrada', 'salida'):
            t = str(e.get(campo) or '')
            u = unicodedata.normalize('NFC', t)
            cuenta['nfc'] += u != t
            v = _reparar(u)
            cuenta['mojibake'] += v != u
            if '�' in v:
                descartar = True
            lineas = v.split('\n')
            sin_ruido = [x for x in lineas if not _ruido_ocr(x)]
            w = _GUION_DE_LINEA.sub(r'\1\2', '\n'.join(sin_ruido))
            cuenta['ruido_ocr'] += (len(sin_ruido) != len(lineas)) or (w != '\n'.join(sin_ruido))
            e[campo] = w
        if descartar:
            cuenta['corruptos'] += 1
            continue
        vivos.append(e)
    # Encabezados y pies: solo en los informes Word del conversor (los únicos con páginas); la ficha de una norma repite
    # «Estado jurídico…» en cada regla de su acto, y eso no es un encabezado.
    repetidas: dict[str, Counter] = {}
    for e in vivos:
        if e.get('forma') == 'informe':
            for x in {x.strip() for x in e['salida'].split('\n') if 0 < len(x.strip()) <= 120}:
                repetidas.setdefault(e.get('documento', ''), Counter())[x] += 1
    secciones = Counter(e.get('documento', '') for e in vivos if e.get('forma') == 'informe')
    for e in vivos:
        quitar = {x for x, c in (repetidas.get(e.get('documento', '')) or {}).items()
                  if c >= 3 and c >= 0.5 * secciones[e.get('documento', '')]} if e.get('forma') == 'informe' else set()
        t = _PAGINA.sub('', e['salida'])
        t = '\n'.join(x for x in t.split('\n') if x.strip() not in quitar)
        cuenta['encabezados'] += t != e['salida']
        e['salida'] = t
    limpios, vistos = [], set()
    for e in vivos:
        for campo in ('entrada', 'salida'):
            t = _espacios(e[campo])
            cuenta['espacios'] += t != e[campo]
            u = _cifras_y_unidades(t)
            cuenta['cifras_y_unidades'] += u != t
            e[campo] = u
        if (not e['entrada'].strip() or len(e['salida']) < MIN_CARACTERES
                or len(re.findall(r'\w+', e['salida'])) < MIN_PALABRAS):
            cuenta['vacios_o_cortos'] += 1
            continue
        from ..evaluacion_modelos import texto_canonico
        clave = (texto_canonico(e['entrada']), texto_canonico(e['salida']))
        if clave in vistos:
            cuenta['duplicados_exactos'] += 1
            continue
        vistos.add(clave)
        limpios.append(e)
    return limpios, dict(cuenta)


def casi_duplicados_agrupados(ejemplos: list[dict], umbral: float) -> tuple[list[dict], dict[str, int]]:
    """072:RF-94, RF-96: los casi duplicados (Jaccard ≥ ``umbral`` de n-gramas de caracteres) de una misma fuente con
    las mismas citas se quedan en uno; los demás pares (dos reglas casi iguales de dos actos: conocimiento distinto)
    se quedan y van al mismo grupo, para que nunca caigan en particiones distintas."""
    from .calidad_dataset_rag import casi_duplicados
    pares = casi_duplicados([f"{e['entrada']}\n{e['salida']}" for e in ejemplos], umbral)
    padre = list(range(len(ejemplos)))

    def raiz(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    fuera: set[int] = set()
    agrupados = 0
    for i, j, _s in pares:
        a, b = ejemplos[i], ejemplos[j]
        if a['fuente'] == b['fuente'] and sorted(a.get('citas') or []) == sorted(b.get('citas') or []) \
                and a.get('tipo') == b.get('tipo') and i not in fuera:
            fuera.add(j)
            continue
        ri, rj = raiz(i), raiz(j)
        if ri != rj:
            padre[rj] = ri
            agrupados += 1
    for i, e in enumerate(ejemplos):
        e['grupo_partido'] = ejemplos[raiz(i)]['grupo']
    return [e for i, e in enumerate(ejemplos) if i not in fuera], {'casi_duplicados': len(fuera),
                                                                   'grupos_unidos': agrupados}


# ------------------------------------------------------------------------------------------ 072:RF-95: el tokenizado
def tokenizador_base() -> tuple[Any, dict[str, str]]:
    """El tokenizador de la base NF4 fijada (``llm_destilacion.ficha_base``), de la caché, sin red; y su identidad."""
    os.environ.setdefault('HF_HUB_OFFLINE', '1')
    from transformers import AutoTokenizer

    from .llm_destilacion import ficha_base
    from ...dominio.runtime_paths import caches_hf
    base = ficha_base()
    # 072:RF-190 (21-12): la web da a cada copia del programa su propia caché de Hugging Face (``configurar_entorno``),
    # vacía en una copia nueva, y el tokenizador ya bajado en la caché del usuario no se veía: el corpus caía con «couldn't
    # connect to huggingface.co». Se busca en las dos, siempre sin red.
    ultimo: OSError | None = None
    for cache in caches_hf():
        try:
            tok = AutoTokenizer.from_pretrained(base['id'], revision=base['revision'], local_files_only=True,
                                                cache_dir=str(cache))
            return tok, {'id': base['id'], 'revision': base['revision']}
        except OSError as exc:
            ultimo = exc
    raise OSError(f"el tokenizador de {base['id']} no está en ninguna caché de este equipo "
                  f"({', '.join(str(c) for c in caches_hf())}): {ultimo}")


def contar_tokens(tok: Any, entrada: str, salida: str) -> int:
    """Los tokens del ejemplo como los ve el entrenamiento (``llm_destilacion.codificar_ejemplos``)."""
    prompt = tok.apply_chat_template([{'role': 'system', 'content': SISTEMA}, {'role': 'user', 'content': entrada}],
                                     tokenize=False, add_generation_prompt=True)
    return len(tok.encode(prompt, add_special_tokens=False)) + len(tok.encode(salida + tok.eos_token,
                                                                            add_special_tokens=False))


def _trozos(texto: str) -> list[str]:
    partes = [p for p in re.split(r'\n(?=\S)', texto) if p.strip()]
    if len(partes) > 1:
        return partes
    return [p for p in re.split(r'(?<=[.;])\s+', texto) if p.strip()] or [texto]


def tokenizar(ejemplos: list[dict], tok: Any, max_tokens: int = MAX_TOKENS) -> tuple[list[dict], dict[str, int]]:
    """Cada ejemplo con sus tokens (RF-95); el que no cabe se parte por párrafos (y un párrafo, por frases) en partes
    seguidas del mismo grupo, «parte i de n»; si ni la pregunta cabe, se quita y se cuenta."""
    out, cuenta = [], Counter({'partidos': 0, 'partes': 0, 'entrada_larga': 0})
    for e in ejemplos:
        n = contar_tokens(tok, e['entrada'], e['salida'])
        if n <= max_tokens:
            out.append({**e, 'tokens': n})
            continue
        base = contar_tokens(tok, e['entrada'] + ' (parte 999 de 999)', '')
        if base >= max_tokens:
            cuenta['entrada_larga'] += 1
            continue
        piezas, actual = [], ''
        cola = list(_trozos(e['salida']))
        while cola:
            p = cola.pop(0)
            prueba = f'{actual}\n{p}' if actual else p
            if base + len(tok.encode(prueba, add_special_tokens=False)) <= max_tokens:
                actual = prueba
                continue
            if not actual:
                if len(p) <= 1:
                    continue
                sub = _trozos(p) if len(_trozos(p)) > 1 else [p[:len(p) // 2], p[len(p) // 2:]]
                cola = sub + cola
                continue
            piezas.append(actual)
            actual = ''
            cola.insert(0, p)
        if actual:
            piezas.append(actual)
        cuenta['partidos'] += 1
        cuenta['partes'] += len(piezas)
        for i, pieza in enumerate(piezas, 1):
            entrada = f"{e['entrada']} (parte {i} de {len(piezas)})"
            out.append({**e, 'entrada': entrada, 'salida': pieza, 'tokens': contar_tokens(tok, entrada, pieza)})
    return out, dict(cuenta)


# ------------------------------------------------------------------------------ 072:RF-96, RF-97: particiones y examen
#: De la menos a la más reservada: una empresa de validación o de prueba nunca entrena.
_ORDEN_RESERVA = ('entrenamiento', 'validacion', 'prueba')


def ejemplos_de_supervision(frenaje: Mapping[str, Sequence[Mapping[str, Any]]]) -> list[dict]:
    """113:RF-134: cada factor de frenaje de una concesionaria como un fragmento citable: la pregunta por su empresa (el
    seudónimo del dataset, que ya no lleva nombre) y los cortes en que la supervisión del PIT lo reportó.

    El mismo factor repetido mes a mes es un solo ejemplo con todos sus cortes: la supervisión copia las viñetas de un
    informe al siguiente y, uno por corte, la puerta de casi duplicados los juntaba todos. Cada ejemplo lleva la
    partición de su empresa (116:RF-19)."""
    juntos: dict[tuple[str, str, str], dict[str, Any]] = {}
    for parte, filas in frenaje.items():
        for f in filas:
            factor = ' '.join(str(f.get('factor') or '').split())
            if not factor:
                continue
            clave = (parte, str(f['empresa']), factor.casefold())
            e = juntos.setdefault(clave, {'empresa': str(f['empresa']), 'factor': factor, 'cortes': set(),
                                          'particion': parte})
            if f.get('corte'):
                e['cortes'].add(str(f['corte']))
    out = []
    for e in juntos.values():
        cortes = sorted(e['cortes'])
        cuando = (f"en los cortes {', '.join(cortes)}" if len(cortes) > 1 else f'en el corte {cortes[0]}' if cortes
                  else 'sin corte')
        out.append({'fuente': 'supervision_pit', 'norma': 'PIT', 'tipo': 'supervision', 'forma': 'frenaje',
                    'grupo': f"supervision:{e['empresa']}", 'documento': '', 'uso': 'propio',
                    'citas': [f'supervisión PIT {c}' for c in cortes],
                    'particion': e['particion'],
                    'entrada': (f"¿Qué factor de frenaje del Plan de Inversiones en Transmisión reportó la supervisión de "
                                f"Osinergmin para la concesionaria {e['empresa']}?"),
                    'salida': (f"{e['factor']} (supervisión mensual del PIT de Osinergmin, {cuando}; concesionaria "
                               f"{e['empresa']}).")})
    return out


def ejemplos_de_documentos(documentos: Mapping[str, Sequence[Mapping[str, Any]]]) -> list[dict]:
    """116:RF-40: cada página u hoja de un expediente del corpus regulatorio (la tabla ``documentos`` del dataset, por
    partición) como un fragmento citable: la pregunta por su entregable, periodo, etapa, tipo de documento y empresa
    (el seudónimo del dataset) y su texto como respuesta. Usuario, 2026-12-17: «esos mismos archivos va a tener que hacer
    el MADRL y las familias, y el RAG, para el siguiente PIT, PIDE, VAD, VNR». Cada documento es su grupo y conserva la
    partición de su empresa (116:RF-19)."""
    out = []
    for parte, filas in documentos.items():
        for d in filas:
            texto = str(d.get('texto') or '').strip()
            if not texto:
                continue
            entregable = str(d.get('entregable') or '')
            norma = _ENTREGABLE_DOCUMENTO.get(entregable)
            etiqueta = norma or 'proceso regulatorio'
            cita = (f"expediente {etiqueta} {d.get('periodo') or 'sin periodo'} · {d.get('etapa')} · "
                    f"{d.get('tipo_documento')} {d.get('documento')} · parte {d.get('parte')}")
            out.append({'fuente': 'expedientes_regulatorios', 'norma': norma, 'tipo': 'expediente',
                        'forma': str(d.get('tipo_documento') or 'documento'),
                        'grupo': f"expediente:{d.get('empresa')}:{d.get('documento')}",
                        # 072:RF-102: el expediente de otra empresa enseña la forma, nunca sus cifras como verdad.
                        'documento': str(d.get('documento') or ''), 'uso': 'forma', 'citas': [cita],
                        'particion': parte,
                        'entrada': USOS['forma'] + ' ' + (f"¿Qué dice la parte {d.get('parte')} del {d.get('tipo_documento')} del {etiqueta} "
                                    f"{d.get('periodo') or ''} (etapa: {d.get('etapa')}) presentado por la concesionaria "
                                    f"{d.get('empresa')}?"),
                        'salida': texto})
    return out


def _contar(que: Mapping[str, int], tope: int | None = None) -> str:
    return '; '.join(f'{k} ({n})' for k, n in sorted(que.items(), key=lambda x: (-x[1], x[0]))[:tope])


def _opcion(a: Mapping[str, Any]) -> str:
    """Una alternativa en palabras: sus tipos de obra y las magnitudes que dice el documento."""
    cifras = [f"{'/'.join(f'{v:g}' for v in a[k])} {u}" for k, u in (('kv', 'kV'), ('mva', 'MVA'), ('km', 'km')) if a.get(k)]
    return ' + '.join(a['tipos']) + (f" ({', '.join(cifras)})" if cifras else '')


def ejemplos_de_historia(observaciones: Mapping[str, Sequence[Mapping[str, Any]]],
                         alternativas: Mapping[str, Sequence[Mapping[str, Any]]]) -> list[dict]:
    """116:RF-66: lo que el regulador observó en los planes anteriores y las alternativas que se compararon, como preguntas
    con su respuesta: por tema y periodo, por empresa (su seudónimo) y periodo, y por cada comparación con su elegida.

    Las filas son datos sin texto; sueltas no enseñan nada. Contadas dicen qué se observa una y otra vez y cuánto queda sin
    subsanar. Una comparación cuyo documento no dice cuál ganó no es ejemplo de elección (116:RF-63).

    Lo de un tema o un periodo entero se cuenta una vez, con todas las empresas de entrenamiento y validación: contado por
    partición, la misma pregunta tenía dos respuestas, las dos parciales, y por parecerse acababan ambas en validación
    (2026-12-27: de 18 ejemplos por tema del VAD no entrenaba ninguno). Un periodo que solo examina se queda en prueba."""
    out: list[dict] = []

    def poner(parte: str, forma: str, tarea: str, grupo: str, cita: str, entrada: str, salida: str) -> None:
        out.append({'fuente': 'historia_planes', 'norma': _ENTREGABLE_DOCUMENTO.get(tarea), 'tipo': 'historia', 'forma': forma,
                    'grupo': f'historia:{grupo}', 'documento': '', 'uso': 'propio', 'citas': [cita], 'particion': parte,
                    'entrada': entrada, 'salida': salida})
    vistas = [f for p in ('entrenamiento', 'validacion') for f in observaciones.get(p) or ()]
    conocidos = {(f.get('tarea'), f.get('periodo')) for f in vistas}
    examina = [f for f in observaciones.get('prueba') or () if (f.get('tarea'), f.get('periodo')) not in conocidos]
    # (partición, filas, si son las cuentas de un plan entero o las de cada empresa)
    vueltas = [('entrenamiento', vistas, True), ('prueba', examina, True), *((p, f, False) for p, f in observaciones.items())]
    for parte, filas, enteras in vueltas:
        por_tema: dict[tuple, list] = {}
        por_periodo: dict[tuple, list] = {}
        por_empresa: dict[tuple, list] = {}
        for f in filas:
            tarea, periodo = str(f.get('tarea') or ''), str(f.get('periodo') or 'sin periodo')
            if not enteras:
                por_empresa.setdefault((tarea, periodo, str(f['empresa'])), []).append(f)
                continue
            por_periodo.setdefault((tarea, periodo), []).append(f)
            for t in f.get('temas') or ():
                por_tema.setdefault((tarea, periodo, str(t)), []).append(f)

        def cierre(fs: Sequence[Mapping[str, Any]]) -> str:
            return _contar(Counter(str(x.get('conclusion') or 'sin conclusión') for x in fs))

        def temas(fs: Sequence[Mapping[str, Any]], tope: int) -> str:
            return _contar(Counter(str(t) for x in fs for t in x.get('temas') or ()), tope)
        for (tarea, periodo, tema), fs in por_tema.items():
            plan = f"{_ENTREGABLE_DOCUMENTO.get(tarea, tarea.upper())} {periodo}"
            poner(parte, 'observaciones_tema', tarea, f'{tarea}:{periodo}:{tema}', f'observaciones al {plan}',
                  f'¿Cuánto observó Osinergmin las propuestas del {plan} en «{tema}» y cómo quedaron esas observaciones?',
                  f"En «{tema}» hubo {len(fs)} observaciones a {len({x['empresa'] for x in fs})} empresas en el {plan}. "
                  f'Conclusión del regulador: {cierre(fs)}.')
        for (tarea, periodo), fs in por_periodo.items():
            plan = f"{_ENTREGABLE_DOCUMENTO.get(tarea, tarea.upper())} {periodo}"
            poner(parte, 'observaciones_periodo', tarea, f'{tarea}:{periodo}', f'observaciones al {plan}',
                  f'¿Qué temas observó más Osinergmin en las propuestas del {plan}?',
                  f'De {len(fs)} observaciones, los temas más repetidos son: {temas(fs, 8)}. Conclusión del regulador: {cierre(fs)}.')
        for (tarea, periodo, empresa), fs in por_empresa.items():
            plan = f"{_ENTREGABLE_DOCUMENTO.get(tarea, tarea.upper())} {periodo}"
            poner(parte, 'observaciones_empresa', tarea, f'{tarea}:{periodo}:{empresa}', f'observaciones al {plan}',
                  f'¿En qué temas observó Osinergmin a la concesionaria {empresa} en el {plan}?',
                  f'Recibió {len(fs)} observaciones, sobre todo en: {temas(fs, 5)}. Conclusión del regulador: {cierre(fs)}.')
    for parte, filas in alternativas.items():
        grupos: dict[tuple, list] = {}
        for a in filas:
            grupos.setdefault((str(a.get('tarea') or ''), str(a.get('periodo') or 'sin periodo'), str(a['grupo'])), []).append(a)
        for (tarea, periodo, grupo), ops in grupos.items():
            elegidas = [a for a in ops if a.get('elegida')]
            otras = [a for a in ops if a.get('elegida') is not None and not a['elegida'] and a.get('tipos')]
            if len(elegidas) != 1 or not elegidas[0].get('tipos') or not otras:
                continue
            plan = f"{_ENTREGABLE_DOCUMENTO.get(tarea, tarea.upper())} {periodo}"
            todas = sorted(_opcion(a) for a in (*elegidas, *otras))
            poner(parte, 'alternativa_elegida', tarea, f'{tarea}:{grupo}', f'alternativas del {plan}',
                  f"En un estudio del {plan} se compararon estas alternativas: {'; '.join(todas)}. ¿Cuál se eligió?",
                  f'Se eligió: {_opcion(elegidas[0])}. Se descartó: ' + '; '.join(sorted(_opcion(a) for a in otras)) + '.')
    return out


def periodos_de_examen(historia: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]] | None) -> set[str]:
    """072:RF-192: los periodos del PIT que el dataset regulatorio deja solo en prueba (116:RF-60)."""
    de: dict[str, set[str]] = {}
    for tabla in (historia or {}).values():
        for parte, filas in tabla.items():
            for f in filas:
                if f.get('tarea') == 'pit' and f.get('periodo'):
                    de.setdefault(parte, set()).add(str(f['periodo']))
    return de.get('prueba', set()) - de.get('entrenamiento', set()) - de.get('validacion', set())


def reservar_plan_de_examen(ejemplos: Iterable[Mapping[str, Any]], registro: RegistroNormativo,
                            periodos: Iterable[str]) -> list[dict]:
    """072:RF-192: a la prueba, lo que sale de un acto cuyo título nombra un plan de examen (lo aprueba, lo modifica o es su
    estudio). Una norma general que solo menciona el periodo sigue entrenando: es la metodología, no la respuesta."""
    periodos = set(periodos)
    del_plan = {acto for acto, n in registro.normas.items() if any(p in str(n.titulo) for p in periodos)
                and (not n.reglas or any(norma_de_clave(r.clave) == 'PIT' for r in n.reglas))}
    # 072:RF-196: el estudio de una red que cita el plan de examen dice qué se aprobó en él: también a la prueba.
    citas = [re.compile(r'\s*[-–—a]\s*'.join(map(re.escape, re.split(r'\s*-\s*', str(p))))) for p in sorted(periodos)]
    return [{**e, 'particion': 'prueba'} if e.get('documento') in del_plan or (
        _de_una_red(e) and any(c.search(f"{e.get('entrada')}\n{e.get('salida')}") for c in citas)) else dict(e)
        for e in ejemplos]


def particionar(ejemplos: Sequence[Mapping[str, Any]], semilla: int = SEMILLA) -> dict[str, list[int]]:
    """Los índices de cada partición, por grupos enteros y estratificados por fuente y norma (RF-96).

    Las reglas y la metodología siempre entrenan: son lo que el modelo tiene que saber («toda la metodología y normas»);
    se examinan con la otra cara de la pregunta (RF-97). En cada estrato con tres grupos o más, al menos uno va a
    validación y otro a prueba, y la décima parte de cada una; el orden de los grupos sale de su huella con la semilla.
    """
    grupos: dict[str, list[int]] = {}
    for i, e in enumerate(ejemplos):
        grupos.setdefault(str(e.get('grupo_partido') or e['grupo']), []).append(i)
    estratos: dict[tuple[str, str], list[str]] = {}
    fijos: set[str] = set()
    parte_fija: dict[str, str] = {}
    for g, idx in grupos.items():
        # 113:RF-134, 116:RF-19: el ejemplo que ya trae su partición (la de su empresa en el dataset regulatorio) la
        # conserva; si un casi duplicado lo junta con otro de otra partición, todo el grupo va a la más reservada
        # (prueba, luego validación): así ninguna empresa de examen se cuela en el entrenamiento.
        propias = {str(ejemplos[i]['particion']) for i in idx if ejemplos[i].get('particion') in _ORDEN_RESERVA}
        if propias:
            parte_fija[g] = max(propias, key=_ORDEN_RESERVA.index)
            continue
        if any(ejemplos[i].get('tipo') in SIEMPRE_ENTRENA for i in idx):
            fijos.add(g)
            continue
        primero = ejemplos[idx[0]]
        estratos.setdefault((str(primero['fuente']), str(primero.get('norma') or '-')), []).append(g)
    parte_de = {g: 'entrenamiento' for g in fijos} | parte_fija
    for _estrato, lista in sorted(estratos.items()):
        lista = sorted(lista, key=lambda g: _huella([semilla, g]))
        n = len(lista)
        n_prueba = max(1, round(FRACCION_PRUEBA * n)) if n >= 3 else 0
        n_val = max(1, round(FRACCION_VALIDACION * n)) if n >= 3 else 0
        for k, g in enumerate(lista):
            parte_de[g] = 'prueba' if k < n_prueba else 'validacion' if k < n_prueba + n_val else 'entrenamiento'
    out: dict[str, list[int]] = {'entrenamiento': [], 'validacion': [], 'prueba': []}
    for g, idx in grupos.items():
        out[parte_de[g]].extend(idx)
    return {p: sorted(v) for p, v in out.items()}


def examen_sin_fuga(examen: list[dict], ejemplos: Sequence[Mapping[str, Any]], entrenamiento: Sequence[int],
                    umbral: float) -> tuple[list[dict], int]:
    """Las preguntas del examen de reglas que entrenan, sin ninguna casi duplicada de un ejemplo de entrenamiento."""
    from .calidad_dataset_rag import casi_duplicados
    entrenan = {str(ejemplos[i]['grupo']) for i in entrenamiento}
    preguntas = [q for q in examen if q['grupo'] in entrenan]
    textos = [f"{ejemplos[i]['entrada']}\n{ejemplos[i]['salida']}" for i in entrenamiento]
    corte = len(textos)
    textos += [q['pregunta'] for q in preguntas]
    malas = {j - corte for i, j, _ in casi_duplicados(textos, umbral) if i < corte <= j}
    return [q for k, q in enumerate(preguntas) if k not in malas], len(malas)


def _normal(texto: str) -> str:
    sin = unicodedata.normalize('NFKD', str(texto).casefold())
    return ' '.join(''.join(c for c in sin if not unicodedata.combining(c)).split())


def acierta(pregunta: Mapping[str, Any], salida: str) -> dict[str, bool]:
    """Si una respuesta cita la norma (su acto) y su numeral (cada número del numeral, o su texto si no tiene)."""
    s = _normal(salida)
    acto = _normal(pregunta['acto']) in s
    numeros = re.findall(r'\d+(?:\.\d+)*', str(pregunta.get('numeral') or ''))
    numeral = (all(re.search(rf'(?<![\d.]){re.escape(x)}(?![\d])', s) for x in numeros) if numeros
               else _normal(pregunta.get('numeral') or '')[:20] in s)
    return {'norma': acto, 'numeral': numeral, 'cita': acto and numeral}


def examinar_respuestas(examen: Sequence[Mapping[str, Any]], salidas: Sequence[str]) -> dict[str, Any]:
    """072:RF-97: la puerta local del examen de la metodología: aciertos de norma, numeral y los dos, por norma."""
    if len(salidas) != len(examen) or not examen:
        raise CorpusConocimientoError(f'{len(salidas)} respuestas para {len(examen)} preguntas del examen')
    filas = [acierta(q, s) for q, s in zip(examen, salidas)]
    por_norma: dict[str, list[bool]] = {}
    for q, f in zip(examen, filas):
        por_norma.setdefault(str(q.get('norma') or 'otras'), []).append(f['cita'])
    tasa = {k: sum(f[k] for f in filas) / len(filas) for k in ('norma', 'numeral', 'cita')}
    return {'preguntas': len(filas), 'acierto_norma': tasa['norma'], 'acierto_numeral': tasa['numeral'],
            'acierto_cita': tasa['cita'], 'umbral': UMBRAL_EXAMEN, 'aprobado': tasa['cita'] >= UMBRAL_EXAMEN,
            'por_norma': {k: sum(v) / len(v) for k, v in sorted(por_norma.items())},
            'fallos': [q['grupo'] for q, f in zip(examen, filas) if not f['cita']]}


# ---------------------------------------------------------------------- 072:RF-93, RF-98, RF-99: construir y auditar
def faltan_fuentes(ejemplos: Iterable[Mapping[str, Any]]) -> list[str]:
    """Las fuentes obligatorias y las normas de la biblioteca sin ningún ejemplo (RF-93), en su orden."""
    ejemplos = list(ejemplos)
    fuentes = {e['fuente'] for e in ejemplos}
    # Cuenta la norma por sus reglas: la metodología de un entregable sale siempre (con sus huecos), aunque la
    # biblioteca no traiga ni una regla suya, y no prueba que el modelo vaya a conocer esa norma.
    normas = {e.get('norma') for e in ejemplos if e['fuente'] == 'normas' and e.get('tipo') == 'regla'}
    return [f for f in FUENTES if f not in fuentes] + [f'normas {n}' for n in NORMAS if n not in normas]


def _para_escribir(e: Mapping[str, Any], parte: str) -> dict[str, Any]:
    """Lo que lleva cada ejemplo escrito: nunca sus nombres reales, su documento ni su grupo legible (RF-92)."""
    # ``particion`` la pone la de su fichero: la que traía un ejemplo del dataset regulatorio ya decidió dónde cae.
    return {'texto': e['entrada'], 'respuesta': e['salida'], 'fuente': e['fuente'], 'norma': e.get('norma'),
            'tipo': e['tipo'], 'forma': e.get('forma'), 'group_id': _huella(['conocimiento', e['grupo']])[:16],
            'particion': parte, 'tokens': e['tokens'], 'citas': list(e.get('citas') or []),
            'uso': e.get('uso') or 'norma'}


def _jsonl(ruta: Path, filas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    texto = ''.join(json.dumps(f, ensure_ascii=False, sort_keys=True) + '\n' for f in filas)
    ruta.write_text(texto, encoding='utf-8', newline='\n')
    datos = ruta.read_bytes()
    return {'ruta': ruta.name, 'sha256': hashlib.sha256(datos).hexdigest(), 'bytes': len(datos),
            'registros': texto.count('\n')}


def construir_corpus(destino: Path | str, *, registro: RegistroNormativo, estudios: Iterable[Mapping[str, Any]],
                     sal: bytes, tokenizador: Any, ficha_tokenizador: Mapping[str, str], fecha: str | None = None,
                     catalogo: Mapping[str, Iterable[str]] | None = None, semilla: int = SEMILLA,
                     huella_biblioteca: str = '', umbral: float | None = None,
                     informe: Callable[..., dict] | None = None,
                     supervision: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
                     documentos: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
                     historia: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]] | None = None) -> dict[str, Any]:
    """El corpus entero en ``destino``: ``colab/`` (lo que sale) y ``local/`` (prueba y examen). Devuelve el manifiesto.

    072:RF-93: sin una de las siete fuentes o una de las cuatro normas, :class:`CorpusConocimientoError` con ``faltan``
    y nada escrito. 072:RF-98: con el mismo contenido que el corpus que ya está, no se reescribe nada y el manifiesto
    dice ``regenerado: False`` (el paquete con la misma huella no vuelve a salir). 072:RF-99: si el informe
    de calidad no pasa, :class:`CorpusConocimientoError` con sus motivos y nada publicado.

    113:RF-134: ``supervision`` son los factores de frenaje del dataset regulatorio por partición
    (:func:`ejemplos_de_supervision`); entran si están y su falta no bloquea.

    116:RF-40: ``documentos`` son las páginas y hojas de los expedientes del corpus regulatorio por partición
    (:func:`ejemplos_de_documentos`); también opcionales.

    116:RF-66: ``historia`` son las observaciones y las alternativas de los planes anteriores (:func:`ejemplos_de_historia`).
    """
    from .calidad_dataset_rag import UMBRAL_CASI_DUPLICADO, informe_de_calidad
    umbral = UMBRAL_CASI_DUPLICADO if umbral is None else umbral
    informe = informe or informe_de_calidad
    destino = Path(destino)
    normativos, examen = ejemplos_normativos(registro, fecha)
    estudios = [*estudios, *estudios_de_la_biblioteca(registro)]        # 072:RF-103
    vocabulario = {p for e in normativos for p in _plano_en_palabras(
        ' '.join(re.findall(r'(?<!\w)[a-záéíóúüñ]{4,}(?!\w)', f"{e.get('entrada')} {e.get('salida')}")))}
    ejemplos = normativos + ejemplos_de_estudios(estudios, sal=None, catalogo=catalogo, vocabulario=vocabulario)
    examina = periodos_de_examen(historia)
    ejemplos = reservar_plan_de_examen(ejemplos, registro, examina)
    if supervision:
        # Los nombres del catálogo también se buscan en el texto libre del factor (el seudónimo de la empresa ya va).
        nombres = {str(c): sorted({str(n) for n in v if str(n).strip()}) for c, v in (catalogo or {}).items()}
        ejemplos += [{**e, 'nombres_reales': [], 'nombres_por_clase': {c: v for c, v in nombres.items() if v}}
                     for e in ejemplos_de_supervision(supervision)]
    if documentos:
        nombres = {str(c): sorted({str(n) for n in v if str(n).strip()}) for c, v in (catalogo or {}).items()}
        ejemplos += [{**e, 'nombres_reales': [], 'nombres_por_clase': {c: v for c, v in nombres.items() if v}}
                     for e in ejemplos_de_documentos(documentos)]
    if historia:
        # Sin texto libre: temas, tipos de obra y cifras; la empresa y el grupo ya son seudónimos del dataset.
        ejemplos += [{**e, 'nombres_reales': [], 'nombres_por_clase': {}}
                     for e in ejemplos_de_historia(historia.get('observaciones') or {}, historia.get('alternativas') or {})]
    faltan = faltan_fuentes(ejemplos)
    if faltan:
        raise CorpusConocimientoError('el corpus de conocimiento no sale: faltan ' + ', '.join(faltan), faltan=faltan)
    limpios, limpieza = limpiar(ejemplos)
    # 072:RF-92, RF-94: los seudónimos después de limpiar. La limpieza une la palabra partida al final de línea
    # («TAS-↵02» → «TAS02»): con los seudónimos antes, la corrida real del 2026-12-06 dejó así nombres a la vista.
    limpios = [aplicar_seudonimos(e, sal) for e in limpios]
    unicos, casi = casi_duplicados_agrupados(limpios, umbral)
    limpieza.update(casi)
    con_tokens, cortes = tokenizar(unicos, tokenizador)
    faltan = faltan_fuentes(con_tokens)
    if faltan:
        raise CorpusConocimientoError('tras la limpieza el corpus se queda sin ' + ', '.join(faltan), faltan=faltan)
    particiones = particionar(con_tokens, semilla)
    preguntas, examen_fuera = examen_sin_fuga(examen, con_tokens, particiones['entrenamiento'], umbral)
    # 072:RF-92: la comprobación propia, por palabra entera y sin tildes, de cada nombre de cada ejemplo.
    a_la_vista = sum(len(nombres_a_la_vista(f"{e['entrada']}\n{e['salida']}",
                                            _patrones({'nombre': e['nombres_reales']}, sal)))
                     for e in con_tokens if e.get('nombres_reales'))
    filas = {p: [_para_escribir(con_tokens[i], p) for i in idx] for p, idx in particiones.items()}
    contenido = _huella({'filas': filas, 'examen': preguntas, 'sistema': SISTEMA, 'tokenizador': dict(ficha_tokenizador),
                         'max_tokens': MAX_TOKENS, 'semilla': semilla, 'limpieza': limpieza, 'cortes': cortes})
    actual = destino / 'colab' / 'dataset_manifest.json'
    if actual.is_file():
        try:
            previo = json.loads(actual.read_text(encoding='utf-8'))
        except ValueError:
            previo = {}
        if previo.get('huella_contenido') == contenido and (destino / 'local' / 'examen_metodologia.jsonl').is_file():
            return {**previo, 'regenerado': False}
    temporal = destino.with_name(f'.{destino.name}.preparando')
    shutil.rmtree(temporal, ignore_errors=True)
    (temporal / 'colab').mkdir(parents=True)
    (temporal / 'local').mkdir(parents=True)
    try:
        # 072:RF-99: el informe de calidad mide todo el corpus y es la puerta; sus ficheros salen con el paquete.
        para_informe = [{'fuente': e['fuente'], 'norma': e.get('norma'), 'entrada': e['entrada'], 'salida': e['salida'],
                         'tokens': e['tokens'], 'citas': e.get('citas') or [],
                         # La misma búsqueda que la propia (``nombres_visibles``): «Ica» no está en «técnica».
                         'nombres_reales': list(e.get('nombres_reales') or [])}
                        for e in con_tokens]
        calidad = informe(para_informe, particiones, temporal / 'colab' / 'calidad', fuentes_obligatorias=FUENTES,
                          normas_obligatorias=NORMAS, numerales=numerales_por_norma(registro), umbral=umbral,
                          fuentes_opcionales=FUENTES_OPCIONALES)
        motivos = list(calidad.get('motivos') or [])
        if a_la_vista:
            motivos.append(f'{a_la_vista} nombres de la distribuidora a la vista sin seudónimo')
        sin_seudonimo = sum(bool(nombres_rotulados(f['respuesta'])) for p in PARTES_COLAB for f in filas[p])
        if sin_seudonimo:                                                                          # 072:RF-191
            motivos.append(f'{sin_seudonimo} ejemplos rotulan una empresa, un proyecto o un libro sin seudónimo')
        internos = sum(bool(_ELEMENTO.search(f"{f['texto']}\n{f['respuesta']}")) for p in PARTES_COLAB for f in filas[p]
                       if f['fuente'] in _NORMA_DE_ESTUDIO)
        if internos:                                                                               # 072:RF-194
            motivos.append(f'{internos} ejemplos llevan el nombre interno de un elemento de la red')
        situados = sum(any(p.search(f"{f['texto']}\n{f['respuesta']}") for p in (_COORDENADAS, *(q for q, _ in _CODIGOS_DE_RED)))
                       for p in PARTES_COLAB for f in filas[p] if _de_una_red(f))
        if situados:                                                                               # 072:RF-196
            motivos.append(f'{situados} ejemplos llevan coordenadas o el código de un elemento de la red')
        largos = sum(e['tokens'] > MAX_TOKENS for e in con_tokens)
        if largos:
            motivos.append(f'{largos} ejemplos pasan de {MAX_TOKENS} tokens')
        for f in FUENTES:
            suyos = [e for e in con_tokens if e['fuente'] == f]
            # 072:RF-192: una fuente que solo habla del plan de examen no entrena, y no por eso falta.
            if examina and suyos and all(e.get('particion') == 'prueba' for e in suyos):
                continue
            if not any(con_tokens[i]['fuente'] == f for i in particiones['entrenamiento']):
                motivos.append(f'la fuente {f} no tiene ejemplos de entrenamiento')
        if motivos:
            raise CorpusConocimientoError('el corpus de conocimiento no pasa su puerta: ' + '; '.join(motivos),
                                          motivos=motivos)
        archivos = {p: _jsonl(temporal / 'colab' / f'{p}.jsonl', filas[p]) for p in PARTES_COLAB}
        locales = {p: _jsonl(temporal / 'local' / f'{p}.jsonl', filas[p]) for p in PARTES_LOCALES}
        locales['examen_metodologia'] = _jsonl(temporal / 'local' / 'examen_metodologia.jsonl', preguntas)
        por = Counter(e['fuente'] for e in con_tokens)
        manifiesto = {
            'schema_version': SCHEMA, 'tipo_corpus': TIPO_CORPUS, 'sistema': SISTEMA, 'prompt_hash': _huella(SISTEMA),
            'perfil_prompt': PERFIL_PROMPT, 'max_tokens': MAX_TOKENS, 'plantilla': 'chat_template del tokenizador base',
            'tokenizador': dict(ficha_tokenizador), 'semilla': semilla,
            'dataset_hash': _huella({p: filas[p] for p in PARTES_COLAB}), 'huella_contenido': contenido,
            'huellas_particion': {p: _huella(filas[p]) for p in PARTES_COLAB}, 'archivos_particion': archivos,
            'por_particion': {p: len(v) for p, v in filas.items()},
            'por_fuente': {f: por.get(f, 0) for f in FUENTES},
            'por_fuente_opcional': {f: por.get(f, 0) for f in FUENTES_OPCIONALES},             # 113:RF-134
            'por_norma': dict(sorted(Counter(str(e.get('norma') or 'otras') for e in con_tokens).items())),
            'normas_por_entregable': {n: sum(1 for e in con_tokens if e['fuente'] == 'normas' and e.get('norma') == n)
                                      for n in NORMAS},
            'por_tipo_estudio': dict(sorted(Counter(e['tipo'] for e in con_tokens if e['fuente'] != 'normas').items())),
            'por_forma': dict(sorted(Counter(str(e.get('forma')) for e in con_tokens).items())),
            # 072:RF-102, RF-103: cuánto de cada fuente es propio, de un antecedente (forma) o de la biblioteca.
            'por_fuente_y_uso': {f: dict(sorted(Counter(str(e.get('uso') or 'norma') for e in con_tokens
                                                        if e['fuente'] == f).items())) for f in FUENTES},
            'limpieza': limpieza, 'cortes': cortes, 'umbral_casi_duplicado': umbral,
            'topes': {'min_caracteres': MIN_CARACTERES, 'min_palabras': MIN_PALABRAS, 'max_tokens': MAX_TOKENS},
            'examen': {'preguntas': len(preguntas), 'quitadas_por_fuga': examen_fuera, 'umbral': UMBRAL_EXAMEN},
            'periodos_de_examen': sorted(examina),                                                 # 072:RF-192
            'huella_biblioteca': huella_biblioteca, 'seudonimos': {'nombres_a_la_vista': a_la_vista},
            'calidad': {'pasa': True, 'carpeta': 'calidad', 'ficheros': ['calidad.json', 'calidad.md',
                                                                          *calidad.get('ficheros', [])]},
            'en_el_equipo': [*PARTES_LOCALES, 'examen_metodologia'], 'regenerado': True}
        # 001:RF-5: los manifiestos por la escritura atómica única, como todo JSON del conversor.
        write_json_atomic(temporal / 'colab' / 'dataset_manifest.json', manifiesto)
        write_json_atomic(temporal / 'local' / 'manifiesto_local.json',
                          {'dataset_hash': manifiesto['dataset_hash'], 'archivos': locales})
        shutil.rmtree(destino, ignore_errors=True)
        os.replace(temporal, destino)
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
    return manifiesto


def _manifiesto(carpeta: Path) -> dict[str, Any]:
    try:
        meta = json.loads((carpeta / 'dataset_manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise CorpusConocimientoError(f'{carpeta.name}: sin manifiesto legible del corpus de conocimiento') from exc
    if meta.get('tipo_corpus') != TIPO_CORPUS or meta.get('prompt_hash') != _huella(meta.get('sistema') or ''):
        raise CorpusConocimientoError(f'{carpeta.name}: no es un corpus de conocimiento íntegro')
    return meta


def leer_particion(dataset: Path | str, parte: str) -> tuple[list[dict], dict[str, Any]]:
    """Los ejemplos de una partición que sale a Colab, comprobados por su huella, y su manifiesto (lo que entrena,
    ``llm_destilacion.entrenar_epoca``). «seleccion» es la validación: el nombre con que miden los demás corpus."""
    dataset = Path(dataset)
    parte = 'validacion' if parte == 'seleccion' else parte
    if parte not in PARTES_COLAB:
        raise CorpusConocimientoError(f'la partición {parte} no sale del equipo')
    meta = _manifiesto(dataset)
    archivo = meta['archivos_particion'][parte]
    datos = (dataset / archivo['ruta']).read_bytes()
    if hashlib.sha256(datos).hexdigest() != archivo['sha256']:
        raise CorpusConocimientoError(f'{parte}: su fichero no es el del manifiesto')
    registros = [json.loads(x) for x in datos.decode('utf-8').splitlines() if x.strip()]
    if _huella(registros) != meta['huellas_particion'][parte]:
        raise CorpusConocimientoError(f'{parte}: sus ejemplos no son los del manifiesto')
    if not registros:
        raise CorpusConocimientoError(f'{parte}: partición vacía')
    return registros, meta


def auditar_para_colab(carpeta: Path | str) -> dict[str, Any]:
    """La puerta del paquete (072:RF-93, RF-99): manifiesto íntegro, las siete fuentes y las cuatro normas con ejemplos
    de entrenamiento, el informe de calidad aprobado con todos sus ficheros, ningún ejemplo por encima del tope y nada
    de la prueba ni del examen. Lo usa ``entrenamiento_remoto.preparar_paquete`` antes de que salga nada."""
    carpeta = Path(carpeta)
    meta = _manifiesto(carpeta)
    motivos = []
    registros = {p: leer_particion(carpeta, p)[0] for p in PARTES_COLAB}
    # 072:RF-199: la fuente que solo habla del plan de examen está entera en la prueba, que no sale; ``construir_corpus`` ya
    # comprobó que es por eso, y el manifiesto lo dice: su periodo y cuántos ejemplos tiene.
    en_prueba = {f for f in FUENTES if meta.get('periodos_de_examen') and (meta.get('por_fuente') or {}).get(f)}
    faltan = [f for f in FUENTES if f not in en_prueba and not any(r['fuente'] == f for r in registros['entrenamiento'])]
    faltan += [f'normas {n}' for n in NORMAS
               if not any(r['fuente'] == 'normas' and r.get('tipo') == 'regla' and r.get('norma') == n
                          for r in registros['entrenamiento'])]
    calidad = carpeta / 'calidad' / 'calidad.json'
    try:
        informe = json.loads(calidad.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        informe = {}
    if not informe.get('pasa'):
        motivos.append('el informe de calidad no está o no pasa')
    for f in (meta.get('calidad') or {}).get('ficheros') or ['calidad.json']:
        if not (carpeta / 'calidad' / f).is_file():
            motivos.append(f'falta el fichero de calidad {f}')
    if any(r['tokens'] > meta['max_tokens'] for v in registros.values() for r in v):
        motivos.append(f"un ejemplo pasa de {meta['max_tokens']} tokens")
    if any(p.name.startswith(('prueba', 'examen')) for p in carpeta.rglob('*')):
        motivos.append('la prueba o el examen están en lo que sale')
    if faltan or motivos:
        raise CorpusConocimientoError('el corpus de conocimiento no sale: '
                                      + '; '.join([*(f'falta {f}' for f in faltan), *motivos]),
                                      faltan=faltan, motivos=motivos)
    return {'ok': True, 'tipo_corpus': TIPO_CORPUS, 'dataset_hash': meta['dataset_hash'],
            'por_particion': {p: len(v) for p, v in registros.items()}, 'por_fuente': meta['por_fuente']}


# ------------------------------------------------------------------------- 072:RF-100: los estudios en el índice local
#: Prefijo de la fuente de un fragmento de estudio en el índice del asistente: ``estudio:<espacio>/<documento>#<sección>``.
PREFIJO_ESTUDIO = 'estudio:'
#: La instantánea local de los estudios elaborados que lee el índice ampliado (077). La escribe quien puede leer los
#: espacios de la web (la herramienta y la web, capas de fuera); el índice, que está en ``aplicacion``, solo la lee.
INSTANTANEA = 'estudios_elaborados.jsonl'


def ruta_instantanea() -> Path:
    from . import almacen
    return almacen.raiz() / INSTANTANEA


def guardar_instantanea(registros: Iterable[Mapping[str, Any]], ruta: Path | str | None = None) -> dict[str, Any]:
    """Los estudios tal cual, sin seudónimos: el índice es local y cita el documento real (RF-100). Se reescribe solo
    si cambian, para que la huella del índice no lo reconstruya sin motivo."""
    ruta = Path(ruta) if ruta else ruta_instantanea()
    filas = [{'fuente': r.get('fuente'), 'espacio': r.get('espacio'), 'documento': r.get('documento'),
              'seccion': r.get('seccion'), 'texto': r.get('texto')} for r in registros if str(r.get('texto') or '').strip()]
    texto = ''.join(json.dumps(f, ensure_ascii=False, sort_keys=True) + '\n' for f in filas)
    if not ruta.is_file() or ruta.read_text(encoding='utf-8') != texto:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(ruta.name + '.tmp')
        temporal.write_text(texto, encoding='utf-8', newline='\n')
        os.replace(temporal, ruta)
    return {'ruta': str(ruta), 'estudios': len(filas), 'sha256': hashlib.sha256(texto.encode('utf-8')).hexdigest()}


def huella_instantanea(ruta: Path | str | None = None) -> str:
    ruta = Path(ruta) if ruta else ruta_instantanea()
    return hashlib.sha256(ruta.read_bytes()).hexdigest() if ruta.is_file() else ''


def es_de_estudio(fuente: str) -> bool:
    return str(fuente).startswith(PREFIJO_ESTUDIO)


def trozos_de_estudios(ruta: Path | str | None = None, tope: int = 1200) -> list[tuple[str, str]]:
    """``(fuente, texto)`` de cada sección de estudio de la instantánea, partida como el resto del corpus ampliado
    (``corpus_proyecto.MAX_TROZO``); el texto empieza por lo que es, para que la búsqueda por palabras lo encuentre."""
    ruta = Path(ruta) if ruta else ruta_instantanea()
    if not ruta.is_file():
        return []
    out = []
    for linea in ruta.read_text(encoding='utf-8').splitlines():
        if not linea.strip():
            continue
        r = json.loads(linea)
        fuente = f"{PREFIJO_ESTUDIO}{r.get('espacio')}/{r.get('documento')}#{r.get('seccion')}"
        cabecera = f"{_TIPO_DE_ESTUDIO.get(str(r.get('fuente')), str(r.get('fuente')))} · {r.get('seccion')}\n"
        texto = str(r.get('texto') or '')
        piezas, actual = [], ''
        for parrafo in texto.split('\n'):
            if actual and len(actual) + len(parrafo) + 1 > tope:
                piezas.append(actual)
                actual = ''
            actual = f'{actual}\n{parrafo}' if actual else parrafo
            while len(actual) > tope:
                piezas.append(actual[:tope])
                actual = actual[tope:]
        if actual:
            piezas.append(actual)
        out += [(fuente if len(piezas) == 1 else f'{fuente} ({i})', cabecera + p) for i, p in enumerate(piezas, 1)]
    return out


def leer_examen(dataset: Path | str) -> list[dict]:
    """Las preguntas del examen de la metodología que dejó :func:`construir_corpus` en ``local`` (072:RF-97)."""
    ruta = Path(dataset) / 'local' / 'examen_metodologia.jsonl'
    if not ruta.is_file():
        raise CorpusConocimientoError(f'{Path(dataset).name}: sin examen de la metodología (local/{ruta.name})')
    return [json.loads(x) for x in ruta.read_text(encoding='utf-8').splitlines() if x.strip()]

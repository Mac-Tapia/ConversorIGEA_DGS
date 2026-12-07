"""La biblioteca normativa en el asistente: el índice y la consulta la leen por su API, no por una copia fija.

Cada regla de la biblioteca es un fragmento del corpus ampliado, con la fuente ``normativa:<acto>#<clave>`` y el texto
«<acto> · <artículo o anexo> · <clave> = <valor> · <estado> · vigente desde … · cita literal». Una norma o una
modificatoria que se añada a la biblioteca entra en la siguiente indexación, porque la huella del corpus incluye la de
la biblioteca. Las normas de solo referencia (técnicas con derechos y bibliografía) van sin texto: título, edición y
cláusula usada. Una cita normativa se comprueba contra la API: la regla tiene que seguir en la biblioteca con el mismo
texto. La biblioteca es universal: nada de una empresa entra en ella.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

from ...dominio.registro_normativo import Norma, Regla, RegistroError, RegistroNormativo, cargar_registro

#: Prefijo de la fuente de un fragmento normativo; lo que sigue es ``<acto>#<clave>``.
PREFIJO = 'normativa:'
#: Lo que se reparte en el texto de una cita literal larga, para que el fragmento quepa en el índice.
TOPE_CITA = 600
CARPETAS = ('config/normativa', 'config/vad')


def biblioteca(repo: Path | str, fecha: str | None = None) -> RegistroNormativo:
    """La biblioteca normativa, por su API (``biblioteca_normativa.cargar_biblioteca``) cuando existe; sin ella, el
    registro de la entrega (``config/normativa`` y ``config/vad``). Es el único punto por el que el asistente la lee."""
    try:
        from ..biblioteca_normativa import cargar_biblioteca
    except ImportError:
        raiz = Path(repo)
        return cargar_registro(*(raiz / c for c in CARPETAS if (raiz / c).is_dir()))
    return cargar_biblioteca(fecha, raiz=Path(repo))


def huella(repo: Path | str) -> str:
    """La huella de la biblioteca: cambia cuando se añade, modifica o retira una norma."""
    try:
        from ..biblioteca_normativa import huella_biblioteca
    except ImportError:
        raiz = Path(repo)
        h = hashlib.sha256()
        for c in CARPETAS:
            for p in sorted((raiz / c).glob('*.json')):
                h.update(f'{c}/{p.name}\n'.encode())
                h.update(p.read_bytes())
        return h.hexdigest()
    return huella_biblioteca(raiz=Path(repo))


def _hoy() -> str:
    return date.today().isoformat()


def _estado(norma: Norma, hoy: str) -> str:
    if norma.solo_referencia:
        return 'solo_referencia'
    if not norma.vigente_en(hoy):
        return 'no_vigente'
    return norma.estado_juridico


def _valor(valor: Any) -> str:
    return valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, sort_keys=True)


def texto_de(norma: Norma, regla: Regla, hoy: str | None = None) -> str:
    """El texto del fragmento de una regla. Una norma de solo referencia no lleva cita: título, edición y cláusula."""
    hoy = hoy or _hoy()
    partes = [norma.acto, regla.articulo_o_anexo or 'sin artículo', f'{regla.clave} = {_valor(regla.valor)}'
              + (f' {regla.unidad}' if regla.unidad else ''), _estado(norma, hoy)]
    if norma.vigencia_desde:
        partes.append(f'vigente desde {norma.vigencia_desde}'
                      + (f' hasta {norma.vigencia_hasta}' if norma.vigencia_hasta else ''))
    partes.append(norma.titulo)
    if norma.solo_referencia:
        partes.append(f'solo referencia: {norma.solo_referencia}' + (f', edición {norma.version}' if norma.version else ''))
    elif regla.cita_literal:
        partes.append(f'cita: {regla.cita_literal[:TOPE_CITA]}')
    if regla.interpretacion:
        partes.append(f'interpretación: {regla.interpretacion[:TOPE_CITA]}')
    return ' · '.join(partes)


def fuente_de(norma: Norma, regla: Regla) -> str:
    return f'{PREFIJO}{norma.acto}#{regla.clave}'


def vigencia_de(norma: Norma, hoy: str | None = None) -> str:
    """``vigente`` o ``historico``, como los ficheros del corpus: una norma derogada o aún no vigente es histórica."""
    return 'vigente' if norma.vigente_en(hoy or _hoy()) else 'historico'


def trozos(registro: RegistroNormativo, hoy: str | None = None) -> list[tuple[str, str, str]]:
    """``(fuente, texto, vigencia)`` de cada regla de la biblioteca, en orden de acto y clave."""
    hoy = hoy or _hoy()
    out = []
    for acto in sorted(registro.normas):
        norma = registro.normas[acto]
        for regla in sorted(norma.reglas, key=lambda r: r.clave):
            out.append((fuente_de(norma, regla), texto_de(norma, regla, hoy), vigencia_de(norma, hoy)))
    return out


def es_normativa(fuente: str) -> bool:
    return str(fuente).startswith(PREFIJO)


def _partes(fuente: str) -> tuple[str, str]:
    acto, _, clave = str(fuente)[len(PREFIJO):].partition('#')
    return acto, clave


def verificar(registro: RegistroNormativo, fuente: str, texto: str, hoy: str | None = None) -> bool:
    """Si la cita sigue en la biblioteca con el mismo texto (047:RF-29, para la norma)."""
    if not es_normativa(fuente):
        return False
    acto, clave = _partes(fuente)
    norma = registro.normas.get(acto)
    regla = next((r for r in (norma.reglas if norma else ()) if r.clave == clave), None)
    return regla is not None and texto_de(norma, regla, hoy) == texto


def _coincide(norma: Norma, regla: Regla, palabras: Iterable[str]) -> bool:
    plano = ' '.join((norma.acto, norma.titulo, regla.clave, regla.articulo_o_anexo, regla.cita_literal,
                      regla.interpretacion, regla.aplicacion)).casefold()
    return all(p in plano for p in palabras)


def consultar_norma(repo: Path | str, clave: str | None = None, texto: str | None = None, fecha: str | None = None,
                    *, politica: Any = None, tope: int = 10) -> dict[str, Any]:
    """La herramienta de lectura del asistente sobre la biblioteca: la regla vigente de ``clave`` en ``fecha`` (con su
    norma, artículo, estado y cita), o las reglas cuyo texto contiene todas las palabras de ``texto``. Solo lectura."""
    del politica  # la biblioteca es pública y universal: no hay datos locales que proteger
    registro = biblioteca(repo, fecha)
    hoy = fecha or _hoy()
    if clave:
        try:
            vigente = registro.regla(clave, fecha)
        except RegistroError as exc:
            return {'herramienta': 'consultar_norma', 'clave': clave, 'existe': False, 'motivo': str(exc),
                    'fuente': f'{PREFIJO}#{clave}', 'vigencia': 'vigente', 'estado_spec': None}
        reglas = [(vigente.norma, vigente.regla)]
    else:
        palabras = [p for p in str(texto or '').casefold().split() if len(p) > 2]
        if not palabras:
            return {'herramienta': 'consultar_norma', 'existe': False, 'motivo': 'falta la clave o el texto',
                    'fuente': PREFIJO, 'vigencia': 'vigente', 'estado_spec': None}
        reglas = [(n, r) for a in sorted(registro.normas) for n in (registro.normas[a],)
                  for r in sorted(n.reglas, key=lambda r: r.clave) if _coincide(n, r, palabras)][:tope]
    if not reglas:
        return {'herramienta': 'consultar_norma', 'texto': texto, 'existe': False, 'motivo': 'ninguna regla coincide',
                'fuente': PREFIJO, 'vigencia': 'vigente', 'estado_spec': None}
    hallados = [{'fuente': fuente_de(n, r), 'texto': texto_de(n, r, hoy), 'clave': r.clave, 'norma': n.acto,
                 'articulo_o_anexo': r.articulo_o_anexo, 'valor': r.valor, 'estado': _estado(n, hoy),
                 'vigencia': vigencia_de(n, hoy)} for n, r in reglas]
    primero = hallados[0]
    return {'herramienta': 'consultar_norma', 'clave': clave, 'texto': texto, 'existe': True, 'reglas': hallados,
            'fuente': primero['fuente'], 'vigencia': primero['vigencia'], 'estado_spec': None,
            'sha256': hashlib.sha256(json.dumps(hallados, ensure_ascii=False, sort_keys=True,
                                                default=str).encode('utf-8')).hexdigest()}


#: 114:RF-77: lo que el asistente contesta de «cómo se seleccionan los módulos en el PIT», con el sitio del código que lo
#: hace; las reglas que lo sostienen se citan desde la biblioteca (``fuente_costos``, ``criterio_seleccion``).
SELECCION_DE_MODULOS_PIT = (
    'Cada obra de una alternativa del PIT se traduce a un módulo estándar del catálogo vigente (la Base de Datos de '
    'Módulos Estándar de transmisión declarada en el perfil, pit.costos; la clase de obra → módulo, en pit.modulos_obra), '
    'y su inversión es el metrado por el costo exacto del módulo (aplicacion/modulos_estandar.costear_obras → '
    'costos_fuentes.valorar_obra): lo que no está en el catálogo se rechaza y la alternativa queda incompleta. La '
    'escalera del PIT (adaptadores/pit/escalera.py) propone las obras de lo que queda fuera de norma con las vinculantes '
    '(el PIT aprobado y las del operador): transformador en paralelo o SET nueva para la capacidad de transformación, '
    'terna para las líneas, compensación para la tensión; cada candidata se valora con COyM y pérdidas en valor presente '
    'a la tasa de la LCE dentro del horizonte de comparación, y se elige la de mínimo costo total que cumple todos los '
    'años (escalera_optima.elegir).')


#: 107:RF-60: la secuencia de cada entregable en la biblioteca; hoy solo el PIT la tiene registrada (num. 5.9).
SECUENCIA_DE = {'pit': 'pit.plan.secuencia'}
#: Las reglas de los artículos de la Norma Tarifas (``tools/registro_norma_tarifas.py``).
PREFIJO_ARTICULO = 'pit.norma_tarifas.'


def _regla_y_norma(registro: RegistroNormativo, clave: str, fecha: str | None) -> tuple[Norma, Regla] | None:
    try:
        vigente = registro.regla(clave, fecha)
    except RegistroError:
        return None
    return vigente.norma, vigente.regla


def procedimiento_de(repo: Path | str, entregable: str = 'pit', fecha: str | None = None) -> dict[str, Any]:
    """107:RF-60: «¿cómo se elabora el PIT según la normativa?», desde la biblioteca y no desde el código: las etapas de
    la secuencia de la norma en su orden, cada una con sus numerales y la cita de la regla de cada numeral (la que
    ``verificar`` acepta). Antes la respuesta salía de ``metodologia_entregables.SECUENCIAS``, escrita en el código."""
    return procedimiento_del_registro(biblioteca(repo, fecha), entregable, fecha)


def procedimiento_del_registro(registro, entregable: str = 'pit', fecha: str | None = None) -> dict[str, Any]:
    """107:RF-60 y 072:RF-90: lo mismo que :func:`procedimiento_de` con el registro ya leído, para que el corpus de
    conocimiento (``corpus_conocimiento``) enseñe la misma respuesta que da el asistente, sin repetirla."""
    hoy = fecha or _hoy()
    clave = SECUENCIA_DE.get(entregable)
    hallada = _regla_y_norma(registro, clave, fecha) if clave else None
    if hallada is None:
        return {'herramienta': 'procedimiento_de', 'entregable': entregable, 'existe': False,
                'motivo': f'la biblioteca normativa no trae {clave or "la secuencia de " + entregable}', 'citas': []}
    norma, sec = hallada
    citas = [{'fuente': fuente_de(norma, sec), 'texto': texto_de(norma, sec, hoy), 'vigencia': vigencia_de(norma, hoy)}]
    etapas, huecos = [], []
    for e in (sec.valor or {}).get('etapas') or ():
        numerales = re.findall(r'\d+(?:\.\d+)+(?:\.[a-z])?', str(e.get('numeral', '')))
        refs = []
        for n in numerales:
            par = _regla_y_norma(registro, PREFIJO_ARTICULO + n, fecha)
            if par is None:
                huecos.append(f'{PREFIJO_ARTICULO}{n}')
                continue
            cita = {'fuente': fuente_de(*par), 'texto': texto_de(par[0], par[1], hoy), 'vigencia': vigencia_de(par[0], hoy)}
            if cita['fuente'] not in {c['fuente'] for c in citas}:
                citas.append(cita)
            refs.append(1 + [c['fuente'] for c in citas].index(cita['fuente']))
        etapas.append({'id': e.get('id'), 'nombre': e.get('nombre'), 'numerales': numerales,
                       'formatos': e.get('formatos', ''), 'citas': refs})
    cabecera = f'Según la {norma.titulo or norma.acto} ({norma.acto}, {sec.articulo_o_anexo}), '
    lineas = [cabecera + f'el {entregable.upper()} se elabora en este orden [1]:']
    for i, e in enumerate(etapas, 1):
        formatos = e['formatos']
        if formatos and formatos.startswith('pit.'):
            formatos = 'los formatos exigidos por el num. 5.7'
        lineas.append(f'{i}. {e["nombre"]} (num. {" y ".join(e["numerales"])}'
                      + (f'; {formatos}' if formatos else '') + ')'
                      + ''.join(f' [{n}]' for n in e['citas']) + '.')
    otras = sorted({_partes(c['fuente'])[0] for c in citas} - {norma.acto})
    lineas.append(f'Estado de la norma en la biblioteca: {_estado(norma, hoy)}'
                  + (f'; con el texto de sus modificatorias: {", ".join(otras)}' if otras else '') + '.')
    return {'herramienta': 'procedimiento_de', 'entregable': entregable, 'existe': True, 'etapas': etapas,
            'citas': citas, 'huecos': huecos, 'respuesta': '\n'.join(lineas), 'fuente': citas[0]['fuente'],
            'vigencia': citas[0]['vigencia'], 'estado_spec': None}


#: Las preguntas de «cómo se elabora/hace/prepara el PIT según la norma» (107:RF-60). Estrecha a propósito: el resto de
#: las preguntas sigue por la recuperación del índice.
PREGUNTA_PROCEDIMIENTO = re.compile(
    r'c[oó]mo\s+se\s+(elabora|hace|prepara|desarrolla|formula)\b.*\b(pit|plan\s+de\s+inversiones(\s+en\s+transmisi[oó]n)?)\b'
    r'.*\b(norma|normativa|reglamento|procedimiento)', re.IGNORECASE)


def entregable_de_la_pregunta(pregunta: str) -> str | None:
    """'pit' si la pregunta es la del procedimiento del PIT según la norma; si no, ``None``."""
    return 'pit' if PREGUNTA_PROCEDIMIENTO.search(str(pregunta or '')) else None


def metodologia_de(repo: Path | str, entregable: str, fecha: str | None = None) -> dict[str, Any]:
    """114:RF-77: la herramienta del asistente para «¿cómo se calcula el <entregable>?»: su metodología
    (``dominio/metodologia_entregables``) con cada regla citada como un fragmento del corpus (fuente y texto que
    ``verificar`` acepta), su secuencia de cálculo y sus huecos; en el PIT, además, cómo se seleccionan los módulos."""
    from ...dominio.metodologia_entregables import metodologia

    registro = biblioteca(repo, fecha)
    hoy = fecha or _hoy()
    met = metodologia(registro, entregable, fecha)
    citas = []
    for aspecto, c in sorted(met.reglas.items()):
        norma = registro.normas.get(c.acto)
        regla = next((r for r in (norma.reglas if norma else ()) if r.clave == c.clave), None)
        if norma is None or regla is None:
            continue
        citas.append({'aspecto': aspecto, 'fuente': fuente_de(norma, regla), 'texto': texto_de(norma, regla, hoy),
                      'valor': c.valor, 'obligatoria': c.obligatoria})
    out = {'herramienta': 'metodologia_de', 'entregable': entregable, 'existe': True, 'citas': citas,
           'secuencia': met.como_dict()['secuencia'], 'huecos': list(met.huecos),
           'fuente': citas[0]['fuente'] if citas else PREFIJO, 'vigencia': 'vigente', 'estado_spec': None}
    if entregable == 'pit':
        out['seleccion_de_modulos'] = {'texto': SELECCION_DE_MODULOS_PIT,
                                       'citas': [c['fuente'] for c in citas
                                                 if c['aspecto'] in ('fuente_costos', 'criterio_seleccion',
                                                                     'horizonte_alternativas_anios',
                                                                     'tasa_actualizacion')]}
    return out
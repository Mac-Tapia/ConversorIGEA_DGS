"""El modelo en uso de las tres familias de lenguaje que se entrenan en Colab (113:RF-159 a RF-162).

Auditoría del 2026-12-09: el alumno de redacción del PIDE (``asistente_redaccion``), el que conoce las normas y los
estudios (``asistente_conocimiento``) y el alumno generativo de órdenes (``asistente_ordenes_llm``) volvían de Colab,
pasaban su puerta a mano y nadie los usaba: ``llm_runtime.redactor`` no lo llamaba nadie, el conocimiento no tenía
puntero y el alumno de órdenes no tenía consumidor. Aquí está el puntero de cada familia, como ``promovido.json`` del
intérprete: se escribe de una vez, guarda el anterior para volver atrás, y un modelo solo se usa si sigue en Ollama con
la huella que aprobó su puerta. Cada uso deja quién respondió.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from . import almacen

#: 113:RF-159: el puntero de cada familia en el almacén del asistente. El de redacción conserva su nombre de la 072
#: (``llm_runtime.PUNTERO_REDACCION``): un puntero puesto a mano antes de hoy sigue valiendo.
PUNTEROS = {'asistente_redaccion': 'redaccion_en_uso', 'asistente_conocimiento': 'conocimiento_en_uso',
            'asistente_ordenes_llm': 'ordenes_llm_en_uso'}
FAMILIAS = tuple(PUNTEROS)
#: 113:RF-162: el registro de cada uso, en el almacén del asistente.
REGISTRO_USOS = 'usos_modelos_lenguaje'
#: El espacio de nombres de los alumnos publicados (047): ningún modelo ajeno se toma por el aprobado.
PATRON_ALUMNO = r'csg-alumno:[a-z0-9][a-z0-9._-]{2,100}'


def _familia(familia: str) -> str:
    if familia not in PUNTEROS:
        raise ValueError(f'{familia} no es una familia de lenguaje con modelo en uso')
    return PUNTEROS[familia]


def en_uso(familia: str) -> dict[str, Any] | None:
    """113:RF-159: el puntero de la familia, o ``None`` si nunca se puso un modelo en uso (o se volvió a antes de él)."""
    puntero = almacen.leer_json(_familia(familia))
    return puntero if isinstance(puntero, dict) and puntero.get('modelo') else None


def poner_en_uso(familia: str, datos: Mapping[str, Any]) -> dict[str, Any]:
    """113:RF-159: pone en uso el modelo aprobado; el puntero se escribe de una vez y guarda el que estaba.

    El anterior se guarda sin su propio anterior: «volver» vuelve un paso, como ``transformer.volver_al_anterior``, y
    el puntero no crece con cada promoción."""
    modelo = str(datos.get('modelo') or '')
    if not re.fullmatch(PATRON_ALUMNO, modelo):
        raise ValueError(f'{modelo or "(sin modelo)"} no es un alumno publicado (csg-alumno:*)')
    if not datos.get('digest'):
        raise ValueError(f'{modelo}: sin la huella con que lo aprobó su puerta')
    previo = en_uso(familia)
    if previo is not None and (previo.get('modelo'), previo.get('digest')) == (modelo, datos['digest']):
        raise ValueError(f'{modelo} ya está en uso')
    anterior = {k: v for k, v in previo.items() if k != 'anterior'} if previo else None
    puntero = {**dict(datos), 'familia': familia, 'activado': almacen.ahora(), 'anterior': anterior}
    almacen.guardar_json(_familia(familia), puntero)
    return puntero


def volver_al_anterior(familia: str) -> dict[str, Any] | None:
    """113:RF-160: el anterior del puntero vuelve a estar en uso; sin anterior, se quita el puntero y la familia responde
    como antes de tener modelo propio. Devuelve lo que queda en uso."""
    actual = en_uso(familia)
    if actual is None:
        return None
    anterior = actual.get('anterior')
    if isinstance(anterior, dict) and anterior.get('modelo'):
        almacen.guardar_json(_familia(familia), {**anterior, 'anterior': None, 'vuelto': almacen.ahora()})
        return en_uso(familia)
    (almacen.raiz() / f'{_familia(familia)}.json').unlink(missing_ok=True)
    return None


def instalado(cliente: Any, modelo: str) -> tuple[dict | None, str | None]:
    """El modelo tal como lo tiene Ollama, o el motivo por el que no se sabe (Ollama no responde, no está)."""
    tags = cliente._pedir('/api/tags')
    if tags is None:
        return None, 'Ollama no responde'
    hallado = next((m for m in tags.get('models') or [] if m.get('name') == modelo), None)
    return hallado, (None if hallado is not None else 'no está instalado en Ollama')


def cliente_en_uso(familia: str, *, tiempo_max_s: float = 180.0, abrir: Callable | None = None,
                   **opciones: Any) -> tuple[Any | None, dict[str, Any]]:
    """113:RF-161: el cliente de Ollama del modelo en uso de la familia y la traza de quién respondería.

    Sin puntero, o con el modelo fuera de Ollama o con otra huella que la aprobada, devuelve ``None`` y la traza dice por
    qué: quien llama sigue como hasta hoy con el modelo de siempre. ``opciones`` van al cliente (el perfil de prompt
    del alumno de órdenes)."""
    from .ollama import ClienteOllama

    puntero = en_uso(familia)
    if puntero is None:
        return None, {'familia': familia, 'origen': 'configurado', 'modelo': None,
                      'motivo': 'sin modelo propio en uso'}
    extra = {'abrir': abrir} if abrir is not None else {}
    cliente = ClienteOllama(modelo=str(puntero['modelo']), tiempo_max_s=tiempo_max_s, pensar=False, **extra,
                            **opciones)
    hallado, motivo = instalado(cliente, cliente.modelo)
    if hallado is not None and hallado.get('digest') != puntero.get('digest'):
        motivo = f"su huella en Ollama ({hallado.get('digest')}) no es la aprobada ({puntero.get('digest')})"
    traza = {'familia': familia, 'modelo': puntero['modelo'], 'digest': puntero.get('digest'),
             'candidate_id': puntero.get('candidate_id'), 'candidato': puntero.get('candidato')}
    if motivo:
        return None, {**traza, 'origen': 'configurado', 'motivo': f"{puntero['modelo']} no se usa: {motivo}"}
    return cliente, {**traza, 'origen': 'aprobado', 'motivo': None}


def anotar_uso(traza: Mapping[str, Any], **contexto: Any) -> dict[str, Any]:
    """113:RF-162: qué modelo de la familia respondió (o el de siempre y por qué), con lo que lo pidió."""
    return almacen.anotar(REGISTRO_USOS, {**dict(traza), **contexto})


# ------------------------------------------------------------------ 072:RF-186: las preguntas de metodología y normativa
_DE_CONOCIMIENTO = re.compile(r'\b(pide|pit|vad|vnr|norma|normas|normativ\w*|metodolog\w*|numeral\w*|art[íi]culos?|'
                              r'resoluci[óo]n|osinergmin|anexo)\b', re.IGNORECASE)


def pregunta_de_conocimiento(texto: str) -> bool:
    """072:RF-186: si la pregunta es de la metodología o la normativa (PIDE, PIT, VAD, VNR, normas, numerales,
    artículos): esas son las que aprendió el modelo de conocimiento; el resto (cómo está hecho el conversor) no."""
    return bool(_DE_CONOCIMIENTO.search(texto or ''))


# ------------------------------------------------------------------ 072:RF-187, RF-188: redactar sin tocar las cifras
_MARCA = re.compile(r'‹[^›]*›')


def _valores_ocultos(original: str, oculto: str) -> list[str] | None:
    """Lo que tapa cada marcador de ``oculto`` en ``original``, en su orden; ``None`` si no se puede saber sin dudas
    (dos marcadores seguidos o un trozo literal que no está donde debe)."""
    literales = _MARCA.split(oculto)
    if not original.startswith(literales[0]):
        return None
    pos, valores, ultimo = len(literales[0]), [], len(literales) - 1
    for i, literal in enumerate(literales[1:], 1):
        if literal:
            fin = original.find(literal, pos + 1)
        else:
            fin = len(original) if i == ultimo else -1          # dos marcadores seguidos: no se sabe dónde se parten
        if fin <= pos:
            return None
        valores.append(original[pos:fin])
        pos = fin + len(literal)
    return valores if pos == len(original) else None


def redactar_parrafo(texto: str, redactar: Callable[[str], str | None], *, catalogo=None) -> tuple[str, str | None]:
    """072:RF-187: el párrafo redactado por el modelo, con sus cifras, códigos y nombres de la plantilla.

    El modelo nunca ve las cifras: recibe el párrafo con cada una oculta (``corpus_redaccion.sin_cifras``) y su
    redacción tiene que traer los mismos marcadores en el mismo orden y pasar la revisión de la puerta
    (``revisar_salida``: ni cifra, ni código, ni nombre que no estén, ni frases repetidas). Entonces cada marcador vuelve
    a su valor. Si no, queda la plantilla y el motivo. Devuelve ``(texto, motivo)``; ``motivo`` es ``None`` si se usó la
    redacción."""
    from .corpus_redaccion import INSTRUCCIONES, revisar_salida, sin_cifras

    oculto = sin_cifras(texto, catalogo)
    valores = _valores_ocultos(texto, oculto)
    if valores is None:
        return texto, 'no se sabe qué tapa cada marcador'
    salida = redactar(f"{INSTRUCCIONES['redaccion']}\n\n{oculto}")
    if not salida or not salida.strip():
        return texto, 'el modelo no redactó'
    salida = salida.strip()
    if _MARCA.findall(salida) != _MARCA.findall(oculto):
        return texto, 'la redacción pierde, cambia o añade un marcador'
    motivos = revisar_salida(oculto, salida, catalogo)
    if motivos:
        return texto, 'la redacción no pasa la revisión: ' + ', '.join(motivos)
    partes = _MARCA.split(salida)
    restaurado = ''.join(p + (valores[i] if i < len(valores) else '') for i, p in enumerate(partes))
    if sin_cifras(restaurado, catalogo) != salida:
        # Cada valor tiene que volver a ocultarse en su sitio: si el modelo cambió lo que rodea a un nombre (quitó
        # «SET» delante, por ejemplo), el valor ya no se sabe si es el mismo dato y queda la plantilla.
        return texto, 'la redacción no devuelve cada valor a su sitio'
    return restaurado, None


def redactor_del_expediente(*, tiempo_max_s: float = 180.0, abrir: Callable | None = None):
    """072:RF-187, RF-188: con el modelo de redacción en uso, la función que redacta un párrafo del expediente y la
    traza de quién redactó; sin él (o fuera de Ollama), ``(None, traza)`` y el expediente sale con su plantilla."""
    from .corpus_redaccion import DECODIFICACION, SISTEMA_REDACCION

    cliente, traza = cliente_en_uso('asistente_redaccion', tiempo_max_s=tiempo_max_s, abrir=abrir)
    if cliente is None:
        return None, traza

    def redactar(instruccion: str) -> str | None:
        return cliente.redactar(SISTEMA_REDACCION, instruccion, semilla=0, temperatura=DECODIFICACION['temperature'],
                                top_p=DECODIFICACION['top_p'], repeat_penalty=DECODIFICACION['repeat_penalty'],
                                repeat_last_n=DECODIFICACION['repeat_last_n'])
    return redactar, traza

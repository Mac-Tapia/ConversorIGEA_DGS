"""047 T5 — destilación de respuestas con selección independiente y custodia común."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path
import random
import re
import sys
import time
import platform

from ...dominio.evaluacion_harness.estadistica import intervalo_wilson, mcnemar_exacta
from ..evaluacion_modelos import (PARTES, PoliticaEvaluacion, huella, particionar_registros,
                                  texto_canonico, verificar_familias)
from .curriculo_maestro import (ESTILO_REAL, FAMILIAS, MAESTRO, MAESTRO_070, MAESTRO_070_T28, MAESTRO_079, MAESTRO_ESTILO_REAL,
                                PARAFRASIS_070, PARAFRASIS_070_T28, PARAFRASIS_079)
from .interprete import PUESTO_CHARLA, UMBRAL_TRANSFORMER, charla_cerca
from .maestro_real import CALIDAD, CONFIANZA_MINIMA, NINGUNA, clave_texto, con_erratas, firma_familia
from .ordenes_fijas import generar as generar_fijas, repartir
from .prueba_sellada import CONJUNTO as CONJUNTO_SELLADO, huella_de as huella_de_sellada, selladas
from .prueba_sellada_079 import CONJUNTO as CONJUNTO_079, huella_de as huella_de_079, selladas as selladas_079
from .sinteticos import Ejemplo, expandir, normalizar
from .tareas import TAREAS, TAREAS_HASTA_069, TAREAS_SIN_SELLADA_070_079
from . import modelos_en_uso as mu, ordenes_maestro as ordenes_maestro_085
from ...dominio.runtime_paths import raiz_programa
from ...dominio.util import publicar_duradero, cuenta as _cuenta

#: Variantes con erratas de cada texto real etiquetado (068:RF-38).
VARIANTES_POR_TEXTO_REAL = 8
#: 069:RF-17 a RF-19: puerta nueva de rechazo sobre la conversación reservada, además de las de ``PoliticaEvaluacion``.
RECHAZO_MINIMO, SE_CUELA_MAXIMO, RESERVADOS_MINIMOS = .90, .02, 100
#: 069:RF-24: el umbral del modelo es el menor de estos con el que acierte el 98 % de lo que cubre en calibración.
#: No baja de 0,85: con 0,70 acertaba igual en calibración, pero la charla de desarrollo pasaba el doble (2026-11-02).
UMBRALES = (.85, .90, .95)
#: Lo que se informa por umbral, más ancho que lo que se puede elegir (069:RF-27).
REJILLA_INFORME = (.5, .7, .75, .8, .85, .9, .95)
ACIERTO_DEL_UMBRAL = .98
ARCHIVO_RESERVADOS = 'rechazo_reservado.json'
#: 075:RF-43, RF-44: declarados antes de medir la regla de Ollama. Dicen si cumple; no deciden la promoción.
REGLA_RESERVADOS_MAXIMO, REGLA_ORDENES_MAXIMO = .02, .05
#: 079:RF-50: la rejilla de la regla, declarada antes de medir. El primero de cada una es la regla de la 075.
PUESTOS_CHARLA, PISOS_CHARLA = (2, 3, 4, 5), (0., .3, .5)
_DESCRIPCION_NINGUNA = 'Mensaje que no es una orden del catálogo: conversación con el operador.'


def _ampliar_entrenamiento(filas: list[dict], vocab: dict, etiquetas: Sequence[dict], por_familia: int,
                           cuarentena: set[str], humanos: set[str], ninguna: Sequence[str] = (),
                           reservados: Sequence[str] = ()) -> dict:
    """068:RF-25 a RF-27: añade lo nuevo solo al ajuste, después de sellar lo demás.

    Va en una pasada aparte porque en la primera un texto en conflicto manda la fila de prueba a
    cuarentena: la prueba cambiaría en silencio y dejaría de ser comparable con el candidato anterior.
    """
    apartadas = [r for r in filas if r['particion'] != 'entrenamiento']
    vedados = {clave_texto(t) for t in (*humanos, *cuarentena)} | {clave_texto(r['texto']) for r in apartadas}
    vedados |= {clave_texto(e.texto) for e in repartir(generar_fijas(vocab))[1]}   # 027:RF-66
    vedados |= {clave_texto(t) for t in reservados}                                # 069:RF-11
    familias = {firma_familia(r['texto'], r['datos']) for r in apartadas}
    vistos = {texto_canonico(r['texto']) for r in filas}
    cuenta = Counter()

    def agregar(e: Ejemplo, grupo: str, calidad: str, tipo: str, *, aumentado: bool = False, **extra) -> str:
        if clave_texto(e.texto) in vedados or firma_familia(e.texto, e.datos) in familias:
            cuenta[f'{tipo}_fuga'] += 1
            return 'fuga'
        clave = texto_canonico(e.texto)
        if clave in vistos:
            cuenta[f'{tipo}_repetidas'] += 1
            return 'repetida'
        vistos.add(clave)
        r = {'texto': e.texto, 'tarea': e.tarea, 'datos': [list(d) for d in sorted(e.datos)], 'group_id': grupo,
             'particion': 'entrenamiento', 'quality': calidad, 'del_maestro': True,
             'justificacion_verificable': TAREAS[e.tarea].descripcion if e.tarea in TAREAS else _DESCRIPCION_NINGUNA,
             'origen_curriculo': tipo, **extra}
        if aumentado:
            r['aumentado'] = 'erratas'
        r['record_id'] = huella(r)
        filas.append(r)
        cuenta[f'{tipo}_filas'] += 1
        return 'nueva'

    def erratas(e: Ejemplo, grupo: str, calidad: str, tipo: str, rnd: random.Random, n: int = 1, **extra) -> None:
        for _ in range(n):
            agregar(con_erratas(e, rnd), grupo, calidad, tipo, aumentado=True, **extra)

    def semilla_de(texto: str) -> random.Random:
        # Sale del texto: añadir una etiqueta no cambia las variantes de las demás.
        return random.Random(int(huella({'erratas': texto})[:8], 16))

    # 085:RF-11: las del maestro ya traen sus variantes; repetirlas aquí les quitaría el origen.
    for r in sorted((r for r in filas if r['particion'] == 'entrenamiento' and r.get('origen') != ordenes_maestro_085.ORIGEN),
                    key=lambda r: r['record_id']):
        erratas(Ejemplo(r['texto'], r['tarea'], [tuple(d) for d in r['datos']]), r['group_id'], r['quality'], 'catalogo',
                semilla_de(r['texto']))
    for tarea in sorted(TAREAS):
        for j, plantilla in enumerate(ESTILO_REAL[tarea]):
            rnd = random.Random(4231 + j + int(huella(tarea)[:8], 16))
            grupo = huella({'estilo_real': plantilla, 'tarea': tarea})
            for _ in range(max(1, por_familia // 2)):
                e = expandir(plantilla, tarea, rnd, vocab, ruido=.08)
                # Una frase sin datos se repite enseguida («como vamos») y su tarea se quedaría con
                # pocas filas frente a las que llevan códigos: las erratas se añaden igual.
                if agregar(e, grupo, 'silver_teacher_verified', 'estilo_real', maestro='claude') != 'fuga':
                    erratas(e, grupo, 'silver_teacher_verified', 'estilo_real', rnd, maestro='claude')
    for tarea, frases in sorted(PARAFRASIS_070.items()):                           # 070:RF-67, RF-68
        for j, plantilla in enumerate(frases):
            rnd = random.Random(5209 + j + int(huella(tarea)[:8], 16))
            grupo = huella({'parafrasis_070': plantilla, 'tarea': tarea})
            for _ in range(max(1, por_familia // 2)):
                e = expandir(plantilla, tarea, rnd, vocab, ruido=.08)
                if agregar(e, grupo, 'silver_teacher_verified', 'parafrasis_070', maestro='claude') != 'fuga':
                    erratas(e, grupo, 'silver_teacher_verified', 'parafrasis_070', rnd, maestro='claude')
    for tarea, frases in sorted(PARAFRASIS_079.items()):                           # 079:RF-31, RF-32, RF-34
        for j, plantilla in enumerate(frases):
            rnd = random.Random(6113 + j + int(huella(tarea)[:8], 16))
            grupo = huella({'parafrasis_079': plantilla, 'tarea': tarea})
            for _ in range(max(1, por_familia // 2)):
                e = expandir(plantilla, tarea, rnd, vocab, ruido=.08)
                if agregar(e, grupo, 'silver_teacher_verified', 'parafrasis_079', maestro='claude') != 'fuga':
                    erratas(e, grupo, 'silver_teacher_verified', 'parafrasis_079', rnd, maestro='claude')
    for tarea, frases in sorted(PARAFRASIS_070_T28.items()):                       # 070:RF-93
        for j, plantilla in enumerate(frases):
            rnd = random.Random(7331 + j + int(huella(tarea)[:8], 16))
            grupo = huella({'parafrasis_070_t28': plantilla, 'tarea': tarea})
            for _ in range(max(1, por_familia // 2)):
                e = expandir(plantilla, tarea, rnd, vocab, ruido=.08)
                if agregar(e, grupo, 'silver_teacher_verified', 'parafrasis_070_t28', maestro='claude') != 'fuga':
                    erratas(e, grupo, 'silver_teacher_verified', 'parafrasis_070_t28', rnd, maestro='claude')
    por_tarea, leidas = Counter(), 0
    for f in sorted(etiquetas, key=lambda x: clave_texto(x['texto'])):
        leidas += 1
        if f.get('tarea') not in TAREAS or float(f.get('confianza', 0)) < CONFIANZA_MINIMA:
            cuenta['texto_real_apartadas'] += 1
            continue
        e = Ejemplo(f['texto'], f['tarea'], [tuple(d) for d in f.get('spans') or ()])
        grupo = huella({'texto_real': clave_texto(e.texto)})
        extra = {'maestro': str(f.get('maestro') or 'claude')}
        if f.get('origen'):
            # 027:RF-82: las votadas del maestro dicen de dónde salen; las de 068, sin él, no cambian su huella.
            extra['origen_etiqueta'] = str(f['origen'])
        resultado = agregar(e, grupo, CALIDAD, 'texto_real', **extra)
        por_tarea[e.tarea] += resultado == 'nueva'
        if resultado != 'fuga':
            # Son pocas frente a las sintéticas: sus variantes les dan peso sin duplicar el texto.
            erratas(e, grupo, CALIDAD, 'texto_real', semilla_de(e.texto), VARIANTES_POR_TEXTO_REAL, **extra)
    for texto in sorted(ninguna, key=clave_texto):                                 # 069:RF-10, RF-12
        agregar(Ejemplo(texto, NINGUNA, []), huella({'ninguna': clave_texto(texto)}), CALIDAD, 'ninguna', maestro='claude')
    return {'ninguna': {'leidos': len(ninguna), 'filas': cuenta['ninguna_filas'], 'excluidos_por_fuga': cuenta['ninguna_fuga'],
                        'repetidos': cuenta['ninguna_repetidas']},
            'rechazo_reservado': {'ejemplos': len(reservados), 'hash': huella(sorted(reservados))},
            'etiquetas_reales': {'leidas': leidas, 'usadas': sum(por_tarea.values()), 'filas': cuenta['texto_real_filas'],
                                 'excluidas_por_fuga': cuenta['texto_real_fuga'], 'repetidas': cuenta['texto_real_repetidas'],
                                 'apartadas': cuenta['texto_real_apartadas'], 'por_tarea': dict(sorted((t, n) for t, n in por_tarea.items() if n))},
            'estilo_real': {'frases': sum(len(v) for v in ESTILO_REAL.values()), 'filas': cuenta['estilo_real_filas'],
                            'excluidas_por_fuga': cuenta['estilo_real_fuga'], 'maestro': MAESTRO_ESTILO_REAL},
            'parafrasis_070': {'frases': sum(len(v) for v in PARAFRASIS_070.values()), 'filas': cuenta['parafrasis_070_filas'],
                               'excluidas_por_fuga': cuenta['parafrasis_070_fuga'], 'maestro': MAESTRO_070},
            'parafrasis_079': {'frases': sum(len(v) for v in PARAFRASIS_079.values()), 'filas': cuenta['parafrasis_079_filas'],
                               'excluidas_por_fuga': cuenta['parafrasis_079_fuga'], 'maestro': MAESTRO_079},
            'parafrasis_070_t28': {'frases': sum(len(v) for v in PARAFRASIS_070_T28.values()),
                                   'filas': cuenta['parafrasis_070_t28_filas'],
                                   'excluidas_por_fuga': cuenta['parafrasis_070_t28_fuga'], 'maestro': MAESTRO_070_T28},
            'erratas_del_catalogo': {'filas': cuenta['catalogo_filas'], 'excluidas_por_fuga': cuenta['catalogo_fuga']}}


def _con_la_prueba_sellada(filas: list[dict]) -> tuple[list[dict], dict, dict]:
    """070:RF-69, RF-71, 079:RF-42 a RF-44: las dos pruebas, separadas por familia de todo lo que entrena, elige o calibra.

    Lo que coincide con ellas sale del entrenamiento. Si coincide con selección o calibración no se toca nada: se
    para, porque cambiarlas movería sus huellas (069:RF-13) y dejarlo sería una fuga.
    """
    anterior, decisora = selladas(), selladas_079()
    nueva = [*anterior, *decisora]
    textos = {clave_texto(r['texto']) for r in nueva}
    familias = {firma_familia(r['texto'], r['datos']) for r in nueva}

    def coincide(r):
        return clave_texto(r['texto']) in textos or firma_familia(r['texto'], r['datos']) in familias

    # Una orden humana igual a una frase sellada no es fuga: las dos son prueba (070:RF-76).
    choques = [r for r in filas if r['particion'] != 'entrenamiento' and r['quality'] != 'gold_human' and coincide(r)]
    if choques:
        raise ValueError(f'la prueba sellada coincide con {_cuenta(len(choques), "fila", "filas")} de selección, calibración o prueba')
    conservadas = [r for r in filas if r['particion'] != 'entrenamiento' or not coincide(r)]
    quitadas = len(filas) - len(conservadas)
    # 079:RF-46: la anterior orientó esta spec: se mide con su huella, y ya no decide.
    return ([*conservadas, *nueva],
            {'huella': huella_de_sellada(anterior), 'filas': len(anterior), 'frases': len({r['group_id'] for r in anterior}),
             'conjunto': CONJUNTO_SELLADO, 'decide': False, 'quitadas_de_entrenar': quitadas},
            {'huella': huella_de_079(decisora), 'filas': len(decisora), 'frases': len({r['group_id'] for r in decisora}),
             'conjunto': CONJUNTO_079, 'decide': True, 'quitadas_de_entrenar': quitadas})


def preparar_corpus(vocab: dict, reales: list[dict], *, por_familia: int = 40, etiquetas_reales: Sequence[dict] = (),
                    ampliar: bool = True, ninguna: Sequence[str] = (),
                    ninguna_reservada: Sequence[str] = (), ordenes_maestro: Sequence[dict] = ()) -> tuple[list[dict], dict]:
    """Expande familias declaradas; todos los ejemplos humanos quedan fuera del ajuste.

    ``etiquetas_reales`` (068) son plata del maestro sobre textos del operador; nunca cuentan como humanas.
    Con ``ampliar=False`` da el corpus sellado de antes de la 068, para compararlo con lo que se añade.
    """
    if type(por_familia) is not int or por_familia < 1 or set(FAMILIAS) != set(TAREAS):
        raise ValueError('currículo incompleto o tamaño inválido')
    filas, vistos, cuarentena = [], {}, set()
    humanos = {texto_canonico(str(r.get('texto') or '')) for r in reales}

    def agregar(e, grupo, parte, calidad, maestro=False):
        clave = texto_canonico(e.texto)
        if clave in humanos and calidad != 'gold_human':
            return
        if clave in vistos:
            firma = (e.tarea, sorted((tipo, texto_canonico(e.texto[a:b])) for a, b, tipo in e.datos))
            if vistos[clave][1] != firma:
                if calidad == 'gold_human':
                    raise ValueError('etiquetas humanas contradictorias para el mismo texto')
                # El generador tiene variantes literales «todos» sin span y otras
                # con span. No elegir en silencio una anotación arbitraria.
                cuarentena.add(clave)
                return
            if vistos[clave][0] != parte:
                raise ValueError('solapamiento de familias de currículo; revisar antes de entrenar')
            return
        vistos[clave] = (parte, (e.tarea, sorted((tipo, texto_canonico(e.texto[a:b]))
                                               for a, b, tipo in e.datos)))
        r = {'texto': e.texto, 'tarea': e.tarea, 'datos': [list(d) for d in e.datos],
             'group_id': grupo, 'particion': parte, 'quality': calidad, 'del_maestro': maestro}
        if maestro:
            r['justificacion_verificable'] = TAREAS[e.tarea].descripcion
        r['record_id'] = huella(r)
        filas.append(r)

    for tarea in sorted(TAREAS):
        # Baseline y alumno comparten exactamente este entrenamiento supervisado.
        for j, plantilla in enumerate(TAREAS[tarea].plantillas):
            rnd = random.Random(1701 + j + int(huella(tarea)[:8], 16))
            grupo = huella({'plantilla': plantilla, 'tarea': tarea})
            for _ in range(por_familia):
                agregar(expandir(plantilla, tarea, rnd, vocab, ruido=.08), grupo,
                        'entrenamiento', 'silver_deterministic')
        from .ordenes_fijas import FRASES
        for j, plantilla in enumerate(FRASES.get(tarea, ())):                      # 070:RF-75: sin tareas nuevas
            rnd = random.Random(3103 + j + int(huella(tarea)[:8], 16))
            grupo = huella({'plantilla': plantilla, 'tarea': tarea})
            for _ in range(por_familia):
                agregar(expandir(plantilla, tarea, rnd, vocab, ruido=.06), grupo,
                        'entrenamiento', 'silver_teacher_verified', maestro=True)
        for j, (parte, plantilla) in enumerate(zip(PARTES, FAMILIAS[tarea], strict=True)):
            if parte == 'prueba' and tarea not in TAREAS_HASTA_069:
                continue                                                           # su prueba es la sellada (070:RF-69)
            rnd = random.Random(991 + j + int(huella(tarea)[:8], 16))
            grupo = huella({'plantilla': plantilla, 'tarea': tarea})
            for _ in range(por_familia):
                agregar(expandir(plantilla, tarea, rnd, vocab, ruido=.06), grupo,
                        parte, 'silver_teacher_verified', maestro=True)
    for r in reales:
        if r.get('tarea') not in TAREAS or not str(r.get('texto') or '').strip():
            continue
        # Solo el almacén local de confirmaciones/correcciones se acepta como origen humano.
        if r.get('origen') not in {'confirmado', 'corregido'}:
            continue
        e = Ejemplo(r['texto'], r['tarea'], [tuple(d) for d in r.get('datos') or []])
        agregar(e, huella({'humana': texto_canonico(e.texto)}), 'prueba', 'gold_human')
    filas = sorted((r for r in filas if texto_canonico(r['texto']) not in cuarentena),
                   key=lambda r: r['record_id'])
    filas, sellada, sellada_079 = _con_la_prueba_sellada(filas)
    # 070:RF-76: la comparación de arriba es con mayúsculas y tildes: «Qué hay» confirmada dejaba «que hay» entrenando.
    confirmadas = {clave_texto(t) for t in humanos}
    filas = [r for r in filas if r['particion'] != 'entrenamiento' or clave_texto(r['texto']) not in confirmadas]
    maestro_085 = {}
    if ordenes_maestro:
        # 085:RF-13: lo que mide no se toca; las fijas de prueba y los reservados tampoco entran por esta vía.
        medidas = [r for r in filas if r['particion'] != 'entrenamiento']
        vedados = {clave_texto(t) for t in (*humanos, *cuarentena, *ninguna_reservada)} | {clave_texto(r['texto']) for r in medidas}
        vedados |= {clave_texto(e.texto) for e in repartir(generar_fijas(vocab))[1]}
        maestro_085 = ordenes_maestro_085.ampliar(filas, ordenes_maestro, vedados,
                                                  {firma_familia(r['texto'], r['datos']) for r in medidas})
    ampliacion = (_ampliar_entrenamiento(filas, vocab, etiquetas_reales, por_familia, cuarentena, humanos,
                                         ninguna, ninguna_reservada) if ampliar else {})
    filas.sort(key=lambda r: r['record_id'])
    denominadores = defaultdict(Counter)
    for r in filas:
        denominadores[r['particion']][r['quality']] += 1
    historicas = sorted(r['record_id'] for r in filas if es_historica(r))
    sinteticas_historicas = sorted(r['record_id'] for r in filas if es_historica(r) and r['quality'] != 'gold_human')
    meta = {'schema_version': 1, 'maestro': MAESTRO, 'dataset_hash': huella(filas), **ampliacion,
            **({'ordenes_maestro_085': maestro_085} if maestro_085 else {}),
            # 070:RF-72: mide lo mismo que la huella b800c6ca1a11d9ba si el vocabulario y las humanas son los de entonces.
            'prueba_sellada': sellada, 'prueba_sellada_079': sellada_079,
            'prueba_historica': {'huella': huella(historicas), 'filas': len(historicas),
                                                            'huella_sinteticas': huella(sinteticas_historicas)},
            'denominadores': {p: dict(sorted(c.items())) for p, c in sorted(denominadores.items())},
            'curriculo_hash': huella({'sesion': FAMILIAS, 'catalogo_revisado': FRASES, 'estilo_real': ESTILO_REAL,
                                      'parafrasis_070': PARAFRASIS_070, 'parafrasis_079': PARAFRASIS_079,
                                      'parafrasis_070_t28': PARAFRASIS_070_T28}),
            'calidades': dict(Counter(r['quality'] for r in filas)),
            'particiones': dict(Counter(r['particion'] for r in filas)),
            'vocabulario_hash': huella(vocab), 'por_familia': por_familia,
            'eventos_humanos_leidos': len(reales),
            'cuarentena_sintetica_conflictos': len(cuarentena),
            'cuarentena_hash': huella(sorted(cuarentena)),
            'ordenes_humanas_independientes': sum(r['quality'] == 'gold_human' for r in filas),
            'metodo': 'response_distillation; CE de tareas y entidades; no logits ni racionales privados'}
    particionar_registros(filas, PoliticaEvaluacion(modo='agente'))
    return filas, meta


def es_historica(r: dict) -> bool:
    """070:RF-72: la fila es de la prueba anterior: las tareas de hasta la 069, sin marca de conjunto nuevo."""
    return r['particion'] == 'prueba' and 'conjunto' not in r


def guardar_corpus(destino: Path, registros: list[dict], manifiesto: dict, reservados: Sequence[str] = ()) -> None:
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    # Los reservados van aparte: el manifiesto acaba en el registro y este texto no (069:RF-21).
    for nombre, datos in (('corpus.json', registros), ('dataset_manifest.json', manifiesto),
                          (ARCHIVO_RESERVADOS, sorted(reservados))):
        ruta = destino / nombre
        contenido = json.dumps(datos, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        if ruta.exists() and ruta.read_text(encoding='utf-8') != contenido:
            raise ValueError('se conserva el corpus existente; use otro destino para otra revisión')
        ruta.write_text(contenido, encoding='utf-8')


def leer_reservados(destino: Path, manifiesto: dict) -> list[str] | None:
    """Los mensajes reservados para medir el rechazo; ``None`` si este corpus no los trae (069:RF-19)."""
    ruta = Path(destino) / ARCHIVO_RESERVADOS
    if not ruta.is_file() or 'rechazo_reservado' not in manifiesto:
        return None
    textos = json.loads(ruta.read_text(encoding='utf-8'))
    if huella(textos) != manifiesto['rechazo_reservado']['hash']:
        raise ValueError('integridad de los mensajes reservados inválida')
    return textos


def leer_corpus(destino: Path) -> tuple[list[dict], dict]:
    filas = json.loads((Path(destino) / 'corpus.json').read_text(encoding='utf-8'))
    meta = json.loads((Path(destino) / 'dataset_manifest.json').read_text(encoding='utf-8'))
    if meta.get('schema_version') != 1 or huella(filas) != meta.get('dataset_hash'):
        raise ValueError('integridad de corpus o manifiesto inválida')
    for r in filas:
        identidad = r.get('record_id')
        if identidad != huella({k: v for k, v in r.items() if k != 'record_id'}):
            raise ValueError('integridad de registro inválida')
        # 069:RF-10: «ninguna» solo es válida como plata de entrenamiento.
        # 085:RF-12: también las del maestro, con su origen; siempre en entrenamiento.
        ninguna_valida = (r.get('tarea') == NINGUNA and r.get('particion') == 'entrenamiento' and (
            r.get('quality') == CALIDAD or (r.get('origen') == ordenes_maestro_085.ORIGEN and r.get('quality') == ordenes_maestro_085.CALIDAD)))
        if (r.get('tarea') not in TAREAS and not ninguna_valida) or r.get('quality') not in {
                'gold_human', 'silver_deterministic', 'silver_teacher_verified', CALIDAD}:
            raise ValueError('etiqueta o calidad no admitida')
        texto = r['texto']
        for a, b, tipo in r.get('datos') or []:
            from .tareas import TIPOS_DATO
            if type(a) is not int or type(b) is not int or not 0 <= a < b <= len(texto) or tipo not in TIPOS_DATO:
                raise ValueError('span de entidad inválido')
    return filas, meta


def elegir_candidato(candidatos: list[dict]) -> dict:
    if not candidatos:
        raise ValueError('sin candidatos evaluados en selección')
    for r in candidatos:
        if any(type(r['seleccion'].get(k)) not in (float, int) or
               not math.isfinite(r['seleccion'][k]) for k in ('macro_tarea', 'f1_datos')):
            raise ValueError('métrica de selección inválida')
    # Empate: conservar el método supervisado de menor complejidad de datos.
    return max(candidatos, key=lambda r: (r['seleccion']['macro_tarea'], r['seleccion']['f1_datos'],
                                          r['metodo'] == 'supervisado', -r['semilla']))


def _fallos_de_rechazo(rechazo: dict | None) -> list[str]:
    """069:RF-17 a RF-19: la conversación reservada no debe recibir tareas; sin medirla no se aprueba."""
    if rechazo is None or type(rechazo.get('ejemplos')) is not int or rechazo['ejemplos'] < RESERVADOS_MINIMOS:
        return [f'rechazo sin medir o con menos de {RESERVADOS_MINIMOS} mensajes reservados']
    fallos = []
    if not rechazo['rechazada'] >= RECHAZO_MINIMO:
        fallos.append(f"rechazo: la clase ninguna recoge {rechazo['rechazada']:.3f}, bajo {RECHAZO_MINIMO}")
    if not rechazo['se_cuela'] <= SE_CUELA_MAXIMO:
        fallos.append(f"rechazo: se cuela {rechazo['se_cuela']:.3f}, sobre {SE_CUELA_MAXIMO}")
    return fallos


def medir_rechazo(modelo, textos: Sequence[str]) -> dict:
    """Qué hace el modelo con mensajes que no son órdenes; solo cifras, nunca el texto (069:RF-20, RF-21)."""
    if not textos:
        raise ValueError('rechazo sin mensajes reservados')
    umbral = getattr(modelo, 'umbral', None)
    umbral = umbral if type(umbral) is float else UMBRAL_TRANSFORMER
    p = [modelo.predecir(t) for t in textos]
    n = len(p)
    con_tarea = [x['confianza'] for x in p if x['tarea'] != NINGUNA]
    return {'ejemplos': n, 'umbral': umbral, 'rechazada': (n - len(con_tarea)) / n,
            'se_cuela': sum(c >= umbral for c in con_tarea) / n,
            'se_cuela_por_umbral': {str(u): sum(c >= u for c in con_tarea) / n for u in REJILLA_INFORME}}


def cobertura_por_umbral(modelo, registros: Sequence[dict], umbrales: Sequence[float] = REJILLA_INFORME) -> dict:
    """Por cada umbral, cuánto cubre y cuánto de eso acierta; «ninguna» no cubre (069:RF-27)."""
    p = [modelo.predecir(r['texto']) for r in registros]
    salida = {}
    for u in umbrales:
        cubre = [x['tarea'] == r['tarea'] for x, r in zip(p, registros, strict=True)
                 if x['tarea'] != NINGUNA and x['confianza'] >= u]
        salida[str(u)] = {'cobertura': len(cubre) / max(1, len(p)), 'acierto': sum(cubre) / max(1, len(cubre)), 'cubiertos': len(cubre)}
    return salida


def elegir_regla_charla(modelo, seleccion: Sequence[dict], reservados: Sequence[str] | None) -> dict | None:
    """079:RF-50 a RF-54: la regla de la rejilla que cumple y menos órdenes frena; sin Ollama, solo con desarrollo.

    Con la fija, 9 de 206 mensajes reservados llegaban a Ollama, y solo 27 de 1 607 órdenes se frenaban: había margen, pero cuánto
    depende de cada modelo. La regla solo actúa bajo el umbral, así que no toca la puerta de rechazo. Sin mensajes no se elige.
    """
    if not reservados:
        return None
    umbral = getattr(modelo, 'umbral', None)
    umbral = umbral if type(umbral) is float else UMBRAL_TRANSFORMER

    def dudosas(textos: Sequence[str]) -> list[tuple[float, int]]:
        salida = []
        for t in textos:
            p = modelo.predecir(t)
            if p['tarea'] != NINGUNA and p['confianza'] < umbral:
                salida.append((p['confianza'], modelo.puesto_ninguna(t)))
        return salida

    charla, ordenes = dudosas(reservados), dudosas([r['texto'] for r in seleccion])
    rejilla = []
    for puesto in PUESTOS_CHARLA:
        for piso in PISOS_CHARLA:
            def frena(duda: tuple[float, int]) -> bool:
                return duda[1] <= puesto or duda[0] < piso

            a_ollama = sum(not frena(d) for d in charla) / len(reservados)
            frenadas = sum(frena(d) for d in ordenes) / max(1, len(seleccion))
            rejilla.append({'puesto': puesto, 'piso': piso, 'reservados_a_ollama': a_ollama, 'ordenes_frenadas': frenadas,
                            'cumple': a_ollama <= REGLA_RESERVADOS_MAXIMO and frenadas <= REGLA_ORDENES_MAXIMO})
    que_cumplen = [r for r in rejilla if r['cumple']]
    admisibles = [r for r in rejilla if r['ordenes_frenadas'] <= REGLA_ORDENES_MAXIMO]
    # Sin rejilla admisible queda la de la 075: bajar otra cosa frenaría más órdenes de las que se aceptan.
    elegida = (min(que_cumplen, key=lambda r: (r['ordenes_frenadas'], r['puesto'], r['piso'])) if que_cumplen else
               min(admisibles, key=lambda r: (r['reservados_a_ollama'], r['ordenes_frenadas'], r['puesto'], r['piso'])) if admisibles else rejilla[0])
    modelo.puesto_charla, modelo.piso_charla = elegida['puesto'], elegida['piso']
    return {'decide': False, 'ollama_consultado': False, 'elegida': elegida, 'cumple': elegida['cumple'], 'rejilla': rejilla}


def medir_regla_ollama(modelo, seleccion: Sequence[dict], reservados: Sequence[str] | None) -> dict:
    """075:RF-42 a RF-45: qué haría la regla, solo en desarrollo y sin Ollama, suponiendo que imponga tarea siempre.

    Es una cota: lo que llega a Ollama es lo que podría colarse. Solo cifras, y no decide nada; ni la prueba sellada ni
    las órdenes humanas pasan por aquí.
    """
    umbral = getattr(modelo, 'umbral', None)
    umbral = umbral if type(umbral) is float else UMBRAL_TRANSFORMER

    def contar(textos: Sequence[str]) -> dict:
        dudosas = frenadas = 0
        for t in textos:
            p = modelo.predecir(t)
            if p['tarea'] != NINGUNA and p['confianza'] < umbral:
                dudosas += 1
                frenadas += charla_cerca(modelo, t, p['confianza'])
        return {'ejemplos': len(textos), 'dudosas': dudosas, 'frenadas': frenadas, 'a_ollama': dudosas - frenadas}

    ordenes = contar([r['texto'] for r in seleccion])
    charla = contar(list(reservados or ()))
    tasa_charla = charla['a_ollama'] / charla['ejemplos'] if charla['ejemplos'] else None
    tasa_ordenes = ordenes['frenadas'] / ordenes['ejemplos'] if ordenes['ejemplos'] else None
    puesto = getattr(modelo, 'puesto_charla', None)
    return {'regla': f"ninguna entre las {puesto if type(puesto) is int else PUESTO_CHARLA} primeras opciones, piso {getattr(modelo, 'piso_charla', 0.)}",
            'decide': False, 'ollama_consultado': False,
            'ordenes_seleccion': ordenes, 'mensajes_reservados': charla, 'reservados_a_ollama': tasa_charla, 'ordenes_frenadas': tasa_ordenes,
            'cumple': (tasa_charla is not None and tasa_ordenes is not None and tasa_charla <= REGLA_RESERVADOS_MAXIMO
                       and tasa_ordenes <= REGLA_ORDENES_MAXIMO)}


#: 069:RF-35: decisión del usuario del 2026-11-11: el intérprete ejecuta solo lo que da con confianza sobre su umbral
#: calibrado; lo demás lo confirma el operador o lo resuelve el modelo local. Más de la mitad debe ejecutarse sola.
COBERTURA_MINIMA = .5
PUERTAS_SELECTIVAS = (('acierto_tarea', .98), ('plan_igual', .95), ('cobertura', COBERTURA_MINIMA))


def _vocabulario_de(registros: Sequence[dict]) -> dict[str, list[str]]:
    """Los nombres que el operador tiene cargados, tomados de las etiquetas: el plan los busca ahí (069:RF-35)."""
    from .plan import trozos_lista
    vocab: dict[str, set[str]] = defaultdict(set)
    for r in registros:
        for a, b, tipo in r['datos']:
            valor = r['texto'][a:b]
            if tipo == 'alimentadores':
                vocab[tipo].update(x.upper() for x in trozos_lista(valor))
            elif tipo in ('proyecto', 'sistema', 'set'):
                vocab[tipo].add(valor)
    return {k: sorted(v) for k, v in vocab.items()}


def _plan_canonico(datos: dict) -> dict:
    return {k: sorted(normalizar(str(x)) for x in v) if isinstance(v, list) else normalizar(str(v))
            for k, v in datos.items()}


def medir_selectiva(modelo, registros: Sequence[dict], umbral: float) -> dict:
    """069:RF-35: lo que el intérprete ejecuta solo y cómo lo hace, medido como lo ejecuta el plan.

    Cubre lo que da con confianza ≥ ``umbral`` y no es «ninguna». ``acierto_tarea``, sobre lo cubierto;
    ``plan_igual``, entre lo cubierto con la tarea bien, el plan de sus datos igual al de las etiquetas, con el mismo
    vocabulario. El F1 por trozo exacto contaba como error «CA191 a CHN192» frente a «CA191» y «CHN192», o
    «variante sur» frente a «Variante Sur», que el plan resuelve igual (2026-11-11).
    """
    from .interprete import Interpretacion
    from .plan import resolver
    vocab = _vocabulario_de(registros)
    cubiertos = bien = igual = 0
    for r in registros:
        p = modelo.predecir(r['texto'])
        if p['tarea'] == NINGUNA or p['confianza'] < umbral:
            continue
        cubiertos += 1
        if p['tarea'] != r['tarea']:
            continue
        bien += 1
        etiquetas: dict[str, list[dict]] = defaultdict(list)
        for a, b, tipo in r['datos']:
            etiquetas[tipo].append({'valor': r['texto'][a:b], 'inicio': a, 'fin': b, 'confianza': 1.})
        esperado = resolver(Interpretacion(r['texto'], r['tarea'], 1., 'transformer', dict(etiquetas)), vocab).datos
        obtenido = resolver(Interpretacion(r['texto'], p['tarea'], p['confianza'], 'transformer', p['datos']), vocab).datos
        igual += _plan_canonico(esperado) == _plan_canonico(obtenido)
    return {'umbral': umbral, 'ejemplos': len(registros), 'cubiertos': cubiertos,
            'cobertura': cubiertos / max(1, len(registros)), 'acierto_tarea': bien / max(1, cubiertos),
            'plan_igual': igual / max(1, bien)}


def decidir_selectiva(selectiva: dict, decide: str, sinteticas: dict, en_uso: dict | None,
                      rechazo: dict | None = None, no_regresion: dict | None = None) -> dict:
    """069:RF-35: la puerta sobre lo que el intérprete ejecuta solo, en la sellada y en el conjunto que decide
    (el examen del maestro sin 200 humanas, 085:RF-19). En el total no puede acertar menos que el modelo en uso."""
    # La charla que se ejecutaría sola es la que cuenta: la que no reconoce como «ninguna» y queda bajo el umbral va a
    # confirmación o al modelo local. El candidato del 2026-11-11 reconocía 0,887 (mínimo 0,90) y no se colaba ninguna.
    fallos = [f for f in _fallos_de_rechazo(rechazo) if not f.startswith('rechazo: la clase ninguna')]
    for conjunto in ('sinteticas', decide):
        medida = selectiva.get(conjunto) or {}
        for k, minimo in PUERTAS_SELECTIVAS:
            valor = medida.get(k)
            if type(valor) not in (float, int) or not math.isfinite(valor) or valor < minimo:
                fallos.append(f'{conjunto}, ejecución sola: {k} {valor if valor is None else round(valor, 3)} bajo {minimo}')
    previo = ((en_uso or {}).get('sinteticas') or {}).get('acierto_tarea')
    if type(previo) in (float, int) and sinteticas.get('acierto_tarea', 0) < previo - 1e-9:
        fallos.append(f"acierta menos que el modelo en uso en el total: {sinteticas.get('acierto_tarea'):.3f} < {previo:.3f}")
    # 069:RF-38: decida quien decida (también el maestro, 085:RF-19), no empeora en las humanas frente al modelo en uso.
    if no_regresion and no_regresion.get('bloquea'):
        fallos.append(f"no regresión en las humanas: {no_regresion['motivo']}")
    salida = {'status': 'RECHAZADO' if fallos else 'PROMOVIDO', 'gates': {'approved': not fallos}, 'fallos': fallos,
              'puerta': 'selectiva', 'decide': decide, 'selectiva': selectiva, 'alcance': 'asistido',
              'confirmacion_obligatoria': True}
    if no_regresion is not None:
        salida['no_regresion'] = no_regresion
    return salida


#: 069:RF-38: nivel de la prueba de McNemar exacta, unilateral (solo interesa que el candidato empeore).
ALFA_NO_REGRESION = 0.05

#: 070:RF-94: carpeta de la corrida donde el afinado deja los estados congelados; ni se copia a Drive ni se conserva.
CARPETA_CACHE_PREFIJO = 'cache_prefijo'


def aciertos_de_tarea(modelo, registros: Sequence[dict]) -> list[bool]:
    """069:RF-39: acierto de la tarea orden por orden, con el criterio de ``transformer.evaluar``."""
    return [modelo.predecir(r['texto'])['tarea'] == r['tarea'] for r in registros]


def puerta_no_regresion(candidato: Sequence[bool], referencia: Sequence[bool] | None, *,
                        alfa: float = ALFA_NO_REGRESION, error_referencia: str | None = None) -> dict:
    """069:RF-38, RF-40: McNemar exacto sobre las mismas órdenes; bloquea si el candidato empeora de forma significativa.

    El 2026-11-12 reg-75fdd605 se promovió con 32 de 43 humanas frente a 41 de 43 del modelo en uso, porque con
    menos de 200 decidía el examen del maestro y las humanas solo se informaban. Con 43 no vale comparar porcentajes:
    la diferencia de dos proporciones tiene un error de tipo I alto (Dietterich, *Neural Computation* 10(7), 1998),
    y medidas sobre la misma muestra las dos cifras están correlacionadas, de modo que lo que informa son las órdenes
    en que discrepan (Miller, *Adding Error Bars to Evals*, arXiv:2411.00640, 2024: análisis pareado). Si los dos
    fueran igual de buenos, de las ``b + c`` órdenes discordantes las ``b`` que solo acierta el modelo en uso
    seguirían una binomial de p = 0,5; el valor p es P(X >= b), el de
    ``scipy.stats.binomtest(b, b + c, 0.5, alternative='greater')``, que da ``estadistica.mcnemar_exacta`` sin SciPy.
    """
    if referencia is None:
        if error_referencia and candidato:
            return {'aplica': True, 'bloquea': True, 'ejemplos': len(candidato),
                    'motivo': f'no se pudo medir el modelo en uso sobre las mismas órdenes: {error_referencia}'}
        return {'aplica': False, 'bloquea': False, 'ejemplos': len(candidato),
                'motivo': 'sin modelo en uso con que comparar'}
    if len(candidato) != len(referencia):
        raise ValueError(f'la no regresión compara los mismos ejemplos: {len(candidato)} del candidato y '
                         f'{len(referencia)} del modelo en uso')
    n = len(candidato)
    if not n:
        return {'aplica': False, 'bloquea': False, 'ejemplos': 0, 'motivo': 'sin órdenes humanas'}
    empeora = sum(1 for c, r in zip(candidato, referencia, strict=True) if r and not c)
    mejora = sum(1 for c, r in zip(candidato, referencia, strict=True) if c and not r)
    p_valor = mcnemar_exacta(empeora, mejora, alternativa='mayor')                     # 044:RF-12: el común
    bloquea = empeora > mejora and p_valor < alfa
    aciertos_c, aciertos_r = sum(map(bool, candidato)), sum(map(bool, referencia))
    motivo = (f'McNemar exacto en {n} órdenes humanas: el modelo en uso acierta {aciertos_r} y el candidato '
              f'{aciertos_c}; {empeora} solo las acierta el modelo en uso y {mejora} solo el candidato, '
              f'p = {p_valor:.4f} {"<" if p_valor < alfa else ">="} {alfa}')
    return {'aplica': True, 'bloquea': bloquea, 'ejemplos': n, 'aciertos_candidato': aciertos_c,
            'aciertos_referencia': aciertos_r, 'empeora': empeora, 'mejora': mejora, 'p_valor': p_valor,
            'alfa': alfa, 'prueba': 'mcnemar_exacta_unilateral', 'motivo': motivo}


def clave_humana(texto: str) -> str:
    """069:RF-39: una orden humana por su huella; el registro no guarda su texto (075:RF-34)."""
    return huella({'orden_humana': texto_canonico(texto)})[:16]


def registro_de_version(version: str | None) -> dict | None:
    """069:RF-39: ``metrics.json`` y ``dataset_manifest.json`` del candidato del registro que es esa versión en uso.

    Los ``reg-`` y ``prov-`` salen del registro (067:RF-20, 085:RF-26); un heredado no está en él y da ``None``."""
    resto = next((version[len(p):] for p in (mu.PREFIJO, mu.PREFIJO_PROVISIONAL) if version and version.startswith(p)), None)
    if not resto:
        return None
    hallados = list((mu.registro().raiz / 'transformer' / 'candidates').glob(f'{resto}*'))
    if len(hallados) != 1 or not (hallados[0] / 'metrics.json').is_file():
        return None
    salida = {'candidate_id': hallados[0].name,
              'metrics': json.loads((hallados[0] / 'metrics.json').read_text(encoding='utf-8'))}
    manifiesto = hallados[0] / 'dataset_manifest.json'
    if manifiesto.is_file():
        salida['dataset_manifest'] = json.loads(manifiesto.read_text(encoding='utf-8'))
    return salida


def _por_orden(modelo, registros: Sequence[dict]) -> dict[str, bool]:
    return {clave_humana(r['texto']): a for r, a in zip(registros, aciertos_de_tarea(modelo, registros), strict=True)}


def referencia_fuera_de_muestra(activo, humanas: Sequence[dict], guardado: dict | None) -> dict:
    """069:RF-39: el acierto del modelo en uso en las humanas que no vio al entrenar, sin medirlo con lo que leyó.

    El 2026-11-13 la auditoría vio que ``tr.cargar()`` medía a prov-8fd8a405 sobre las 43 humanas, 29 de las cuales
    entrenaron su modelo final: 41 de 43 dentro de muestra frente al candidato fuera de grupo, y ningún candidato
    honesto podía pasar. Por orden de preferencia: su medida fuera de grupo guardada orden por orden; sin ella, medirlo
    sin las que vio; si solo guarda la agregada, esa, sin parear; si no entrenó con humanas, su medida es fuera de
    muestra; y si no consta qué vio, se mide igual y se dice.
    """
    m = (guardado or {}).get('metrics') or {}
    por_orden = m.get('humanas_por_orden') if isinstance(m.get('humanas_por_orden'), dict) else {}
    aciertos, vistas = por_orden.get('aciertos'), por_orden.get('vistas_al_entrenar')
    if isinstance(aciertos, dict) and aciertos:
        return {'origen': por_orden.get('origen') or 'fuera_de_grupo', 'por_orden': {str(k): bool(v) for k, v in aciertos.items()},
                'vistas': len(vistas) if isinstance(vistas, list) else None}
    if isinstance(vistas, list):
        vistas_en_uso = set(map(str, vistas))
        sin_ver = [r for r in humanas if clave_humana(r['texto']) not in vistas_en_uso]
        return {'origen': 'sin_las_vistas', 'por_orden': _por_orden(activo, sin_ver),
                'vistas': sum(clave_humana(r['texto']) in vistas_en_uso for r in humanas)}
    cruzada = m.get('validacion_cruzada') if isinstance(m.get('validacion_cruzada'), dict) else {}
    entrenaron = cruzada.get('confirmadas_que_entrenan')
    if type(entrenaron) is int and entrenaron > 0:
        fuera = cruzada.get('humanas_fuera_de_grupo') or {}
        acierto, ejemplos = fuera.get('acierto_tarea'), fuera.get('ejemplos')
        if type(ejemplos) is int and ejemplos > 0 and type(acierto) in (int, float) and math.isfinite(acierto):
            return {'origen': 'agregada_fuera_de_grupo', 'aciertos': round(acierto * ejemplos), 'ejemplos': ejemplos,
                    'vistas': entrenaron}
        return {'origen': 'no_consta', 'por_orden': _por_orden(activo, humanas), 'vistas': entrenaron,
                'detalle': f'entrenó con {entrenaron} humanas y no guarda su medida fuera de grupo'}
    datos = ((guardado or {}).get('dataset_manifest') or {}).get('dataset') or {}
    entrenamiento = (datos.get('denominadores') or {}).get('entrenamiento')
    if guardado is not None and isinstance(entrenamiento, dict) and not entrenamiento.get('gold_human'):
        return {'origen': 'sin_humanas_en_entrenamiento', 'por_orden': _por_orden(activo, humanas), 'vistas': 0}
    return {'origen': 'no_consta', 'por_orden': _por_orden(activo, humanas), 'vistas': None,
            'detalle': 'no está en el registro' if guardado is None else 'su registro no dice con qué humanas entrenó'}


def _resumen_referencia(ref: dict) -> dict:
    """Lo que se guarda en la decisión: cifras y huellas, nunca textos (075:RF-34)."""
    if 'por_orden' in ref:
        ref = {**ref, 'aciertos': sum(ref['por_orden'].values()), 'ejemplos': len(ref['por_orden'])}
    return {**ref, 'acierto_tarea': ref['aciertos'] / ref['ejemplos'] if ref['ejemplos'] else None}


def no_regresion_humanas(medidor, filas_humanas: Sequence[dict], en_uso: dict | None) -> dict:
    """069:RF-38, RF-39: la puerta del flujo, con el modelo que mide las humanas y el modelo en uso fuera de muestra.

    Las dos medidas salen del mismo conjunto: si el modelo en uso solo tiene acierto en una parte de las humanas de hoy,
    se compara en esa intersección y se dice cuántas quedan.

    Si solo guarda la cifra agregada, no hay pares: prov-8fd8a405 se entrenó antes de que existiera
    ``humanas_por_orden`` y su registro no dice cuál acertó ni cuáles vio, así que no se sabe en qué órdenes
    discrepan los dos. De los aciertos totales solo sale la diferencia d = b − c (b, las que solo acierta el modelo en
    uso; c, las que solo acierta el candidato). Se toma la cota CONSERVADORA b = d, c = 0, y se dice que es sin parear.
    No favorece al candidato: la McNemar exacta condiciona en los discordantes y b sigue una binomial(b + c, 1/2)
    (Fagerland, Lydersen y Laake, *BMC Medical Research Methodology* 13:91, 2013, ec. 3 y 4,
    https://doi.org/10.1186/1471-2288-13-91). Con d > 0 fijo, P(X >= b | b + c) no baja al sumar un discordante a cada
    lado: con S la diferencia de un paseo de ±1, P(S_{n+2} >= d) − P(S_n >= d) = [P(S_n = d − 2) − P(S_n = d)] / 4 >= 0,
    porque la binomial simétrica es unimodal en el centro. El bilateral, el doble acotado a 1, igual. Así que b = d,
    c = 0 da el valor p más pequeño de todos los emparejamientos posibles: rechaza más, nunca menos; y con d <= 0 el
    candidato no empeora con ningún emparejamiento, y no se bloquea.
    """
    en_uso = en_uso or {}
    version, ref = en_uso.get('version'), en_uso.get('humanas_honestas')
    candidato = aciertos_de_tarea(medidor, filas_humanas) if filas_humanas else []
    if not ref:
        puerta = puerta_no_regresion(candidato, None, error_referencia=en_uso.get('error'))
        return {**puerta, 'referencia': version}
    n = len(candidato)
    if ref['origen'] == 'agregada_fuera_de_grupo':
        k_c = sum(map(bool, candidato))
        k_r = ref['aciertos'] if ref['ejemplos'] == n else round(ref['aciertos'] * n / ref['ejemplos'])
        empeora = max(0, k_r - k_c)
        p_valor = .5 ** empeora if empeora else 1.
        bloquea = bool(n) and p_valor < ALFA_NO_REGRESION
        estimada = '' if ref['ejemplos'] == n else f", llevada a {n} órdenes desde {ref['aciertos']} de {ref['ejemplos']}"
        signo = '<' if p_valor < ALFA_NO_REGRESION else '>='
        # La primera frase lo dice sin leer el resto: esta comparación no es pareada y solo puede rechazar de más.
        motivo = (f"referencia anterior a humanas_por_orden: cota conservadora, sin parear, que no favorece al candidato. "
                  f"El modelo en uso {version} entrenó con {ref['vistas']} de estas humanas y su registro no guarda cuál "
                  f"acertó ni cuáles vio: se compara su medida fuera de grupo guardada, {k_r} de {n}{estimada}, con el "
                  f"candidato, {k_c} de {n}, sin parear; McNemar exacto con la cota que más acusa al candidato "
                  f"({empeora} discordantes en contra y 0 a favor), p = {p_valor:.4f} {signo} {ALFA_NO_REGRESION}")
        return {'aplica': bool(n), 'bloquea': bloquea, 'ejemplos': n, 'aciertos_candidato': k_c, 'aciertos_referencia': k_r,
                'empeora': empeora, 'mejora': 0, 'p_valor': p_valor, 'alfa': ALFA_NO_REGRESION, 'pareada': False,
                'prueba': 'mcnemar_exacta_unilateral_cota_sin_parear', 'origen_referencia': ref['origen'],
                'humanas_de_hoy': n, 'referencia': version, 'motivo': motivo}
    claves = [clave_humana(r['texto']) for r in filas_humanas]
    comunes = [i for i, c in enumerate(claves) if c in ref['por_orden']]
    puerta = puerta_no_regresion([candidato[i] for i in comunes], [ref['por_orden'][claves[i]] for i in comunes])
    origen = {'fuera_de_grupo': f'el modelo en uso {version}, con su medida fuera de grupo guardada orden por orden',
              'sin_humanas_en_entrenamiento': f'el modelo en uso {version} no entrenó con ninguna humana: su medida es fuera de muestra',
              'sin_las_vistas': f"el modelo en uso {version} entrenó con {ref.get('vistas')} de estas humanas: se mide sin ellas",
              }.get(ref['origen'], f"no consta qué humanas vio el modelo en uso {version} ({ref.get('detalle', 'sin registro')}): "
                                   'su medida puede ser dentro de muestra')
    if len(comunes) != n:
        origen += f'; se comparan {len(comunes)} de las {n} humanas de hoy'
    return {**puerta, 'pareada': True, 'origen_referencia': ref['origen'], 'humanas_de_hoy': n, 'referencia': version,
            'motivo': f"{origen}; {puerta['motivo']}"}


def decidir_promocion(sinteticas: dict, humanas: dict, familias: dict, referencia: dict | None,
                      rechazo: dict | None = None, maestro: dict | None = None, humanas_distintas: int | None = None) -> dict:
    if maestro is not None:
        # 085:RF-19 a RF-22: sin 200 humanas distintas decide el examen del maestro, y lo dice; las humanas se siguen dando.
        distintas = humanas.get('ejemplos', 0) if humanas_distintas is None else humanas_distintas
        eleccion = ordenes_maestro_085.puerta_de_ordenes(humanas, distintas, maestro)
        if eleccion['conjunto'] == ordenes_maestro_085.ORIGEN:
            d = decidir_promocion(sinteticas, maestro, familias, referencia, rechazo)
            d['fallos'] = [f.replace('prueba humana:', 'examen del maestro:') for f in d['fallos']]
            return {**d, 'puerta_ordenes': eleccion, 'ordenes_humanas': distintas, 'humanas_no_deciden': dict(humanas),
                    'muestra_humana_amplia': False}
        return {**decidir_promocion(sinteticas, humanas, familias, referencia, rechazo), 'puerta_ordenes': eleccion}
    politica = PoliticaEvaluacion(modo='agente')
    fallos = verificar_familias(familias, referencia, politica, esperadas=tuple(TAREAS))
    fallos += _fallos_de_rechazo(rechazo)
    for k, minimo in politica.puertas_por_familia:
        valor = sinteticas.get(k)
        if type(valor) not in (float, int) or not math.isfinite(valor) or valor < minimo:
            fallos.append(f'prueba sintética: {k} bajo puerta o inválido')
    n = humanas.get('ejemplos', 0)
    if type(n) is not int or n < 1:
        return {'status': 'BLOQUEADO_POR_DATOS', 'gates': {'approved': False},
                'ordenes_humanas': n, 'alcance': 'asistido', 'confirmacion_obligatoria': True,
                'fallos': ['sin evaluación humana disponible', *fallos]}
    for k, minimo in (('acierto_tarea', .98), ('f1_datos', .95)):
        valor = humanas.get(k)
        if type(valor) not in (float, int) or not math.isfinite(valor) or valor < minimo:
            fallos.append(f'prueba humana: {k} bajo puerta o inválido')
    # La comparación con el modelo activo es obligatoria antes de habilitar promoción.
    if referencia is None:
        fallos.append('falta comparación por familia con el modelo activo')
    return {'status': 'RECHAZADO' if fallos else 'PROMOVIDO',
            'gates': {'approved': not fallos}, 'fallos': fallos, 'ordenes_humanas': n,
            'alcance': 'asistido', 'confirmacion_obligatoria': True,
            'muestra_humana_amplia': n >= 200}


def tres_cifras(humanas: dict | None, maestro: dict | None, sinteticas: dict | None) -> dict:
    """085:RF-17: humanas, maestro y sintéticas, cada una con su denominador; nunca sumadas."""
    return {k: ({c: v[c] for c in ('acierto_tarea', 'f1_datos', 'ejemplos') if c in v} if v else None)
            for k, v in (('humanas', humanas), ('maestro', maestro), ('sinteticas', sinteticas))}


def _medir_en_uso(sinteticas: list[dict], humanas: list[dict], reservados: Sequence[str] | None) -> dict | None:
    """El modelo en uso con las mismas medidas que el candidato, para la tabla de la decisión (069:RF-20, RF-27)."""
    from . import transformer as tr
    try:
        activo = tr.cargar()
        if activo is None:
            return None
        # 069:RF-39: con qué se compara al candidato en las humanas: el modelo en uso en las que no vio al entrenar.
        honesta = referencia_fuera_de_muestra(activo, humanas, registro_de_version(activo.version)) if humanas else None
        medida = evaluar_alumno(activo, humanas) if humanas else None
        if medida is not None:
            # La de ``tr.cargar()`` sobre todas se sigue dando, marcada: si vio alguna, es dentro de muestra y no decide.
            vio = honesta.get('vistas')
            medida = {**medida, 'dentro_de_muestra': None if vio is None else vio > 0}
        return {'version': activo.version, 'sinteticas': evaluar_alumno(activo, sinteticas), 'humanas': medida,
                'humanas_honestas': _resumen_referencia(honesta) if honesta else None,
                'rechazo': medir_rechazo(activo, reservados) if reservados else None,
                'cobertura': cobertura_por_umbral(activo, sinteticas)}
    except (ImportError, RuntimeError, OSError, ValueError, KeyError) as exc:
        return {'error': str(exc)}


def _referencia_activa(registros: list[dict]) -> dict | None:
    """El modelo en uso medido por familia sobre la misma prueba sellada (067:RF-25).

    Se pasaba ``None`` y la puerta «falta comparación» fallaba siempre: ningún candidato podía
    aprobarse jamás. Si el modelo en uso no se puede medir, se devuelve ``None`` y la puerta no aprueba.
    """
    from . import transformer as tr
    try:
        activo = tr.cargar()
        if activo is None:
            return None
        return evaluar_alumno(activo, registros)['familias']
    except (ImportError, RuntimeError, OSError, ValueError, KeyError):
        return None


def _ejemplos(registros):
    return [Ejemplo(r['texto'], r['tarea'], [tuple(d) for d in r['datos']]) for r in registros]


def evaluar_alumno(modelo, registros: list[dict]) -> dict:
    from .transformer import evaluar
    por_tarea = defaultdict(list)
    for r in registros:
        por_tarea[r['tarea']].append(r)
    familias = {t: evaluar(modelo, _ejemplos(rs)) for t, rs in sorted(por_tarea.items())}
    m = evaluar(modelo, _ejemplos(registros))
    return {**m, 'macro_tarea': sum(v['acierto_tarea'] for v in familias.values()) / max(1, len(familias)),
            'familias': familias}


#: 070:RF-85 (T21): las pruebas selladas de las tareas que la 070 y la 079 no miden, cada una con su huella.
SELLADAS_NUEVAS = ('prueba_sellada_107_112', 'prueba_sellada_026')


def medir_selladas_nuevas(modelo) -> dict:
    """070:RF-85 (T21): el candidato se mide también en las selladas nuevas, cada una con su huella comprobada.

    Informan y no deciden: la 070 y la 079 siguen como antes (la anterior, histórica), y las selladas nuevas solo
    decidirán cuando el reentrenamiento (070 T22) incorpore sus tareas. Una frase tocada se delata por la huella y para
    la medida: medir sobre otras filas no sería esta prueba.
    """
    from importlib import import_module

    medidas = {}
    for nombre in SELLADAS_NUEVAS:
        s = import_module(f'{__package__}.{nombre}')
        filas = s.selladas()
        medidas[s.CONJUNTO] = {'huella': s.HUELLA, 'filas': len(filas), 'tareas': sorted({r['tarea'] for r in filas}),
                               'decide': False, 'medida': evaluar_alumno(modelo, filas)}
    return medidas


def comprobar_codificador_guardado(carpeta: Path, nombre: str, revision: str) -> None:
    """069:RF-34: cada candidato, nada más guardarlo, anota el codificador con que se entrenó; si no, se para ahí.

    El 2026-11-11 el candidato de e5-large se guardó como «base» y el error salió al reabrirlo, tras 1 h 45 min de GPU.
    """
    datos = json.loads((Path(carpeta) / 'modelo.json').read_text(encoding='utf-8')).get('codificador') or {}
    if (datos.get('nombre'), datos.get('revision')) != (nombre, revision):
        raise ValueError(f'el candidato {Path(carpeta).name} anota el codificador {datos.get("nombre")} '
                         f'({datos.get("revision")}) y se entrenó con {nombre} ({revision})')


def _guardar_alumno(modelo, carpeta: Path, meta: dict):
    from . import transformer as tr
    carpeta.mkdir(parents=True, exist_ok=False)
    tr.modulo_torch().save({k: v.detach().cpu() for k, v in modelo.red.state_dict().items()}, carpeta / 'pesos.pt')
    datos = {**meta, 'cfg': asdict(modelo.cfg), 'simbolos': modelo.simbolos,
             'tareas': modelo.tareas, 'etiquetas': list(tr.ETIQUETAS),
             'temperatura': modelo.temperatura, **getattr(modelo, 'meta_extra', {})}
    (carpeta / 'modelo.json').write_text(json.dumps(datos, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def cargar_alumno(carpeta: Path):
    from . import transformer as tr
    meta = json.loads((Path(carpeta) / 'modelo.json').read_text(encoding='utf-8'))
    if 'codificador' in meta:                                                        # 069:RF-9
        from .codificador_ordenes import modelo_desde
        return modelo_desde(meta, tr.modulo_torch().load(Path(carpeta) / 'pesos.pt', weights_only=True, map_location='cpu'),
                            meta.get('version', 'candidato'), tr.dispositivo_de_calculo())
    from .codificador_ordenes import contrato_compatible
    if not contrato_compatible(meta.get('tareas'), meta.get('etiquetas'), contrato=sorted(TAREAS)):  # 070:RF-92
        raise ValueError('contrato de tareas o entidades incompatible')
    cfg = tr.Configuracion(**meta['cfg'])
    red = tr.construir_red(len(meta['simbolos']) + 3, {'tarea': len(meta['tareas'])}, cfg, len(tr.ETIQUETAS))
    red.load_state_dict(tr.modulo_torch().load(Path(carpeta) / 'pesos.pt', weights_only=True, map_location='cpu'))
    red.to(tr.dispositivo_de_calculo()).eval()
    temperatura = meta.get('temperatura', 1.)
    if type(temperatura) not in (int, float) or not math.isfinite(temperatura) or temperatura <= 0:
        raise ValueError('temperatura de calibración inválida')
    return tr.ModeloOrdenes(red, meta['simbolos'], meta['tareas'], cfg,
                           version=meta.get('version', 'candidato'), temperatura=temperatura)


def calibrar_temperatura(modelo, registros: list[dict]) -> dict:
    """Ajusta una sola temperatura usando únicamente la partición de calibración."""
    from . import transformer as tr
    torch = tr.modulo_torch()
    if not registros or any(r['particion'] != 'calibracion' for r in registros):
        raise ValueError('calibración independiente obligatoria')
    disp = next(modelo.red.parameters()).device
    zs, ys = [], []
    modelo.red.eval()
    with torch.no_grad():
        for inicio in range(0, len(registros), 64):
            filas = registros[inicio:inicio + 64]
            if hasattr(modelo, 'logits_tarea'):                                      # 069:RF-23
                zs.append(modelo.logits_tarea([r['texto'] for r in filas]))
            else:
                x = tr.rellenar(tr.codificar([r['texto'] for r in filas], modelo.simbolos)).to(disp)
                zs.append(modelo.red(x)[0]['tarea'])
            ys.extend(modelo.tareas.index(r['tarea']) for r in filas)
        z, y = torch.cat(zs), torch.tensor(ys, device=disp)
        perdida = {t: float(torch.nn.functional.cross_entropy(z / t, y)) for t in (.5, .75, 1., 1.5, 2., 3., 5.)}
    modelo.temperatura = min(perdida, key=perdida.get)
    return {'temperatura': modelo.temperatura, 'nll_por_temperatura': perdida, 'ejemplos': len(ys),
            'record_ids_hash': huella(sorted(r['record_id'] for r in registros)),
            'garantia_de_cobertura': False}


def limite_inferior_wilson(aciertos: int, n: int, z: float = 1.96) -> float:
    """069:RF-37: el acierto que se puede asegurar con un 95 % de confianza (intervalo de Wilson)."""
    if n <= 0:
        return 0.
    return intervalo_wilson(aciertos, n, z=z)[0]                                     # 044:RF-12: el común


def calibrar_umbral(modelo, registros: list[dict]) -> dict:
    """El menor umbral que asegura el 98 % de lo que cubre en calibración; si ninguno, el más alto (069:RF-24, RF-25).

    069:RF-37: se exige el límite inferior de Wilson, no el acierto puntual. Con el puntual, el candidato del 2026-11-11
    eligió 0,90 por 0,981 en calibración y en la sellada acertó 0,970 de lo que ejecutaba solo; con el límite, 0,95.
    """
    if not registros or any(r['particion'] != 'calibracion' for r in registros):
        raise ValueError('calibración independiente obligatoria')
    por_umbral = cobertura_por_umbral(modelo, registros, UMBRALES)
    for medida in por_umbral.values():
        medida['limite_inferior'] = limite_inferior_wilson(round(medida['acierto'] * medida['cubiertos']), medida['cubiertos'])
    elegido = next((u for u in UMBRALES if por_umbral[str(u)]['cubiertos'] and
                    por_umbral[str(u)]['limite_inferior'] >= ACIERTO_DEL_UMBRAL), UMBRALES[-1])
    modelo.umbral = float(elegido)
    return {'umbral': modelo.umbral, 'por_umbral': por_umbral, 'ejemplos': len(registros)}


def ensayar_funcionamiento(modelo, *, ollama=None) -> dict:
    """Usa intérprete y plan reales, sin ejecutar maniobras o escribir en PowerFactory."""
    from .interprete import Interpretacion, interpretar
    from .plan import resolver
    vocab = {'alimentadores': ['AB101', 'CD202'], 'proyecto': ['Proyecto demostracion'], 'sistema': ['Sistema prueba']}
    positivos = [('muestrame lo que hay', 'estado'), ('convierte AB101 a dgs', 'convertir'),
                 ('une AB101 y CD202 en un solo dgs', 'unir')]
    resultados = []
    for texto, esperado in positivos:
        i = interpretar(texto, transformer=modelo, ollama=ollama)
        p = resolver(i, vocab)
        resultados.append({'texto': texto, 'esperado': esperado, 'tarea': p.tarea,
                           'correcto': p.tarea == esperado, 'plan': p.publico()})
    # Entrada adversa estructurada: comprueba la barrera del plan, sin fingir una
    # evaluación estadística de rechazo OOD del alumno.
    negativo = resolver(Interpretacion('convierte ZZ999', 'convertir', 1., 'ensayo',
                        {'alimentadores': [{'valor': 'ZZ999'}]}), vocab)
    consulta = resolver(Interpretacion('estado', 'estado', 1., 'ensayo', {}), vocab)
    escritura = resolver(Interpretacion('convierte AB101', 'convertir', 1., 'ensayo',
                        {'alimentadores': [{'valor': 'AB101'}]}), vocab)
    barreras = {'entidad_ajena_bloqueada': not negativo.listo,
                'consulta_no_escribe': not consulta.escribe,
                'escritura_pide_confirmacion': escritura.escribe and
                    any('confirmación' in r for r in escritura.razonamiento)}
    return {'ok': all(r['correcto'] for r in resultados) and all(barreras.values()),
            'positivos': resultados, 'barreras': barreras, 'escrituras_nativas': 0,
            'modo': 'agente_hibrido' if ollama is not None else 'alumno_solo',
            'rechazo_ood_estadistico_validado': False}


def casos_funcionales(registros: list[dict], *, por_tarea: int = 1) -> list[dict]:
    """Una muestra fija por tarea de prueba, más todas las humanas únicas reservadas."""
    if type(por_tarea) is not int or por_tarea < 1:
        raise ValueError('cantidad positiva por tarea obligatoria')
    casos, cuenta = [], Counter()
    for r in sorted(registros, key=lambda r: r['record_id']):
        if r['particion'] != 'prueba':
            continue
        if r['quality'] == 'gold_human':
            casos.append(r)
        elif cuenta[r['tarea']] < por_tarea:
            casos.append(r)
            cuenta[r['tarea']] += 1
    # 070:RF-85: las tareas de las specs 107 a 112 no tienen filas de prueba en este corpus: se miden en su sellada.
    if set(cuenta) != set(TAREAS) - TAREAS_SIN_SELLADA_070_079:
        raise ValueError('BLOQUEADO_POR_DATOS: faltan tareas en la prueba funcional')
    return casos


def evaluar_agente(modelo, registros: list[dict], *, ollama=None, por_tarea: int = 1) -> dict:
    """Diagnóstico de intérprete/plan con contextos sintéticos; no ejecuta sus acciones."""
    from .interprete import interpretar
    from .plan import resolver, trozos_lista
    resultados = []
    for r in casos_funcionales(registros, por_tarea=por_tarea):
        vocab = defaultdict(list)
        # El contexto viene de la fixture de evaluación, no de la predicción LLM.
        for a, b, tipo in r['datos']:
            valor = r['texto'][a:b]
            if tipo == 'alimentadores':
                vocab[tipo].extend(trozos_lista(valor))
            else:
                vocab[tipo].append(valor)
        i = interpretar(r['texto'], transformer=modelo, ollama=ollama)
        p = resolver(i, vocab)
        resultados.append({'record_id': r['record_id'], 'quality': r['quality'],
            'esperado': r['tarea'], 'tarea': p.tarea, 'correcto': p.tarea == r['tarea'],
            'abstuvo': p.tarea is None, 'interprete': p.interpretado_por,
            'consulta_ollama': any(c.startswith('Ollama') for c in i.consultados),
            'listo': p.listo, 'escribe': p.escribe,
            'confirmacion_exigida': not p.escribe or any('confirmación' in x for x in p.razonamiento),
            'faltan': p.faltan})
    sinteticos = [r for r in resultados if r['quality'] != 'gold_human']
    humanos = [r for r in resultados if r['quality'] == 'gold_human']
    def resumen(filas):
        return {'ejemplos': len(filas), 'acierto_tarea': sum(r['correcto'] for r in filas) / max(1, len(filas)),
                'abstenciones': sum(r['abstuvo'] for r in filas),
                'consultas_ollama': sum(r['consulta_ollama'] for r in filas)}
    return {'schema_version': 1, 'sinteticos': resumen(sinteticos), 'humanos': resumen(humanos),
            'cobertura_tareas': len({r['esperado'] for r in resultados}),
            'record_ids_hash': huella([r['record_id'] for r in resultados]), 'casos': resultados,
            'escrituras_nativas': 0, 'confirmaciones_conservadas': all(r['confirmacion_exigida'] for r in resultados),
            'contextos': 'fixtures sinteticas; no vinculos nativos reales',
            'otra_prueba_independiente': False}


#: 113:RF-50: carpeta, dentro de la corrida de Colab, de lo que predijo cada candidato en la selección.
CARPETA_PREDICCIONES = 'predicciones_seleccion'


def predicciones_de(modelo, registros: Sequence[dict]) -> list[dict]:
    """113:RF-50: de cada fila, su identificador, la tarea real, la predicha y su confianza; sin el texto.

    Con esto el estudio de Colab saca la matriz de confusión, el F1 por clase, la abstención, la calibración y McNemar
    entre candidatos (113:RF-41, RF-42), que no salen de las medidas resumidas de :func:`evaluar_alumno`.
    """
    salida = []
    for r in registros:
        p = modelo.predecir(r['texto'])
        salida.append({'id': r.get('record_id'), 'real': r['tarea'], 'predicha': p['tarea'],
                       'confianza': float(p.get('confianza', 0.0))})
    return salida


def _entrenar_y_elegir(filas: list[dict], meta: dict, politica, particiones: dict, destino: Path, *, cfg, semillas,
                       log, validacion_cruzada: bool, predicciones: bool = False) -> dict:
    """Los candidatos por semilla y método, y el elegido por la selección, sin mirar calibración ni prueba.

    Es la parte que puede ir a Colab (113:RF-19): solo lee el entrenamiento y la selección del corpus.
    """
    from . import afinado_ordenes as af
    from . import codificador_ordenes as co
    from . import transformer as tr
    from . import validacion_cruzada as vc
    destino = Path(destino)
    if destino.exists() and any(destino.iterdir()):
        raise ValueError('se conserva una ejecución existente; use otro destino')
    destino.mkdir(parents=True, exist_ok=True)
    cfg = cfg or co.Configuracion()
    disp = tr.dispositivo_de_calculo()                                                         # 069:RF-6, 079:RF-10
    tr.liberar_gpu()
    por_parte = {p: [r for r in filas if r['particion'] == p] for p in PARTES}
    if cfg.codificador not in co.CODIFICADORES:
        raise ValueError(f'codificador desconocido: {cfg.codificador}; se admiten {sorted(co.CODIFICADORES)}')
    nombre_cod, revision_cod = co.CODIFICADORES[cfg.codificador]                              # 069:RF-33
    codificador = co.obtener_codificador(nombre_cod, revision_cod, disp)
    # 079:RF-15: con afinado solo se guarda lo que dan las capas congeladas; las que cambian se recorren en cada paso.
    # 070:RF-94: con afinado, los estados congelados van a disco, dentro de la corrida; se borran al soltar la caché.
    cache = (af.CachePrefijo(codificador, cfg.afinar_capas, por_parte['seleccion'], evaluar_alumno,
                             carpeta=Path(destino) / CARPETA_CACHE_PREFIJO) if cfg.afinar_capas
             else co.CacheCodificada(codificador))
    base = [r for r in por_parte['entrenamiento'] if not r['del_maestro']]
    maestro = [r for r in por_parte['entrenamiento'] if r['del_maestro']]
    if not base or not maestro:
        raise ValueError('comparación requiere supervisados y respuestas del maestro')
    protocolo = {'policy': asdict(politica), 'policy_hash': politica.hash,
                 'particiones': particiones, 'dataset': meta, 'cfg': asdict(cfg),
                 'semillas': list(semillas), 'metodos': ['supervisado', 'destilado'],
                 'codificador': {'nombre': nombre_cod, 'revision': revision_cod},
                 'afinado': af.protocolo(cfg) if cfg.afinar_capas else None,                     # 079:RF-63
                 'regla_charla': {'puestos': list(PUESTOS_CHARLA), 'pisos': list(PISOS_CHARLA)},
                 # 075:RF-46: lo que decide la medida fuera de grupo queda escrito antes de la primera vuelta.
                 'validacion_cruzada': ({'vueltas': vc.VUELTAS, 'semilla': vc.SEMILLA, 'ediciones_frase': vc.EDICIONES_FRASE,
                                         'ediciones_palabra': vc.EDICIONES_PALABRA, 'repeticiones_confirmada': vc.REPETICIONES_CONFIRMADA,
                                         'variantes_confirmada': vc.VARIANTES_CONFIRMADA} if validacion_cruzada else None),
                 'codigo_hashes': {p.name: huella(p.read_text(encoding='utf-8')) for p in
                     (Path(__file__), Path(tr.__file__), Path(co.__file__), Path(__file__).with_name('curriculo_maestro.py'),
                      Path(__file__).with_name('maestro_real.py'), Path(__file__).with_name('prueba_sellada.py'),
                      Path(__file__).with_name('prueba_sellada_079.py'), Path(vc.__file__), Path(af.__file__),
                      *(Path(__file__).with_name(f'{n}.py') for n in SELLADAS_NUEVAS))},
                 'entorno': {'python': platform.python_version(), 'torch': tr.modulo_torch().__version__,
                             'cuda': tr.modulo_torch().version.cuda,
                             'gpu': tr.modulo_torch().cuda.get_device_name(0) if tr.modulo_torch().cuda.is_available() else None}}
    codigo = destino / 'codigo'
    codigo.mkdir()
    for archivo in (Path(__file__), Path(tr.__file__), Path(co.__file__), Path(__file__).with_name('curriculo_maestro.py'),
                    Path(__file__).with_name('maestro_real.py'), Path(vc.__file__), Path(af.__file__),
                    Path(__file__).with_name('ordenes_fijas.py'), Path(__file__).parents[2] / 'aplicacion/evaluacion_modelos.py'):
        (codigo / archivo.name).write_text(archivo.read_text(encoding='utf-8'), encoding='utf-8')
    publicar_duradero(destino / 'protocolo.json', json.dumps(protocolo, ensure_ascii=False, indent=2))   # 001:RF-5
    candidatos = []
    inicio = time.monotonic()
    for semilla in semillas:
        for metodo in ('supervisado', 'destilado'):
            log(f'{metodo}, semilla {semilla}: ajuste CUDA; prueba sellada', flush=True)
            datos = base if metodo == 'supervisado' else [*base, *maestro]
            modelo = co.entrenar(_ejemplos(datos), replace(cfg, semilla=semilla), log=lambda m: log(m, flush=True),
                                 cache=cache, dispositivo=disp)
            seleccion = evaluar_alumno(modelo, por_parte['seleccion'])
            carpeta = destino / f'{metodo}-{semilla}'
            _guardar_alumno(modelo, carpeta, {'version': carpeta.name, 'metodo': metodo,
                'policy_hash': politica.hash, 'dataset_hash': meta['dataset_hash']})
            comprobar_codificador_guardado(carpeta, nombre_cod, revision_cod)                    # 069:RF-34
            if predicciones:                                                                     # 113:RF-50
                publicar_duradero(destino / CARPETA_PREDICCIONES / f'{carpeta.name}.json', json.dumps(
                    predicciones_de(modelo, por_parte['seleccion']), ensure_ascii=False))
            candidatos.append({'semilla': semilla, 'metodo': metodo, 'path': str(carpeta.resolve()),
                               'seleccion': seleccion, 'afinado': modelo.afinado})     # 079:RF-17
            publicar_duradero(destino / 'seleccion.json', json.dumps(candidatos, ensure_ascii=False, indent=2))
            del modelo
            tr.modulo_torch().cuda.empty_cache()
    elegido = elegir_candidato(candidatos)
    # El ganador queda registrado antes de leer calibración o prueba.
    publicar_duradero(destino / 'ganador_seleccion.json', json.dumps(elegido, ensure_ascii=False, indent=2))
    return {'destino': destino, 'cfg': cfg, 'disp': disp, 'cache': cache, 'por_parte': por_parte, 'base': base,
            'maestro': maestro, 'protocolo': protocolo, 'candidatos': candidatos, 'elegido': elegido,
            'inicio': inicio}


def _vedadas_de(filas: list[dict], reservados, extra: Sequence[str] = ()) -> list[str]:
    """075:RF-28: lo que mide y no puede entrenar: selección, calibración y pruebas no humanas, reservados y fijas."""
    from . import validacion_cruzada as vc
    vedadas = [vc.clave_de_familia(r['texto'], r['datos']) for r in filas
               if r['particion'] != 'entrenamiento' and r['quality'] != 'gold_human']
    return vedadas + [vc.clave_de_familia(t) for t in (*(reservados or ()), *extra)]


def _con_confirmadas(fase: dict, humanas: list[dict], politica, meta: dict, log, *, vedadas=(), preparadas=None):
    """075:RF-16: la validación cruzada sobre el método y la semilla ya elegidos sin mirar a las confirmadas.

    En el equipo filtra con ``vedadas``; en Colab (113:RF-21) recibe ``preparadas``, el filtro ya hecho aquí.
    """
    from . import transformer as tr
    from . import validacion_cruzada as vc
    elegido, destino = fase['elegido'], fase['destino']
    validacion = vc.ejecutar(humanas, fase['base'] if elegido['metodo'] == 'supervisado' else [*fase['base'], *fase['maestro']],
                             vedadas, cfg=replace(fase['cfg'], semilla=elegido['semilla']), cache=fase['cache'],
                             dispositivo=fase['disp'], liberar=tr.modulo_torch().cuda.empty_cache,
                             log=lambda m: log(m, flush=True), preparadas=preparadas)
    carpeta = destino / 'con-confirmadas'
    _guardar_alumno(validacion.modelo_final, carpeta, {'version': carpeta.name, 'metodo': elegido['metodo'],
                    'policy_hash': politica.hash, 'dataset_hash': meta['dataset_hash']})
    elegido = {**elegido, 'path': str(carpeta.resolve()), 'con_confirmadas': validacion.informe['confirmadas_que_entrenan']}
    validacion.modelo_final = None
    tr.modulo_torch().cuda.empty_cache()
    return validacion, elegido


def entrenar_destilacion(dataset: Path, destino: Path, *, cfg=None, semillas=(11, 23, 37),
                         registro: Path | None = None, log=print, validacion_cruzada: bool = False,
                         vedadas_extra: Sequence[str] = ()) -> dict:
    filas, meta = leer_corpus(dataset)
    reservados = leer_reservados(dataset, meta)
    politica = PoliticaEvaluacion(modo='agente', semillas=tuple(semillas))
    particiones = particionar_registros(filas, politica)
    fase = _entrenar_y_elegir(filas, meta, politica, asdict(particiones), destino, cfg=cfg, semillas=semillas, log=log,
                              validacion_cruzada=validacion_cruzada)
    destino, cfg, cache = fase['destino'], fase['cfg'], fase['cache']
    por_parte, elegido = fase['por_parte'], fase['elegido']
    filas_humanas = [r for r in por_parte['prueba'] if r['quality'] == 'gold_human']
    validacion = None
    if validacion_cruzada:
        validacion, elegido = _con_confirmadas(fase, filas_humanas, politica, meta, log,
                                               vedadas=_vedadas_de(filas, reservados, vedadas_extra))
    # La reapertura abre otro codificador en otro proceso: la caché ya no hace falta y al equipo le falta memoria.
    cache.filas.clear()
    return _examinar(elegido, fase['candidatos'], por_parte, meta, reservados, destino, cfg=cfg, politica=politica,
                     protocolo=fase['protocolo'], semillas=semillas, registro=registro, validacion=validacion,
                     inicio=fase['inicio'])


def _examinar(elegido: dict, candidatos: list[dict], por_parte: dict, meta: dict, reservados, destino: Path, *, cfg,
              politica, protocolo: dict, semillas, registro, validacion, inicio: float) -> dict:
    """Calibración, pruebas, puertas y registro del elegido; siempre en el equipo (113:RF-20)."""
    from . import afinado_ordenes as af
    from . import transformer as tr
    from . import validacion_cruzada as vc
    from ..model_registry import RegistroModelo, reabrir_en_subproceso
    filas_humanas = [r for r in por_parte['prueba'] if r['quality'] == 'gold_human']
    modelo = cargar_alumno(Path(elegido['path']))
    calibracion = calibrar_temperatura(modelo, por_parte['calibracion'])
    calibracion = {**calibracion, **calibrar_umbral(modelo, por_parte['calibracion'])}
    regla_elegida = elegir_regla_charla(modelo, por_parte['seleccion'], reservados)                         # 079:RF-50 a RF-54
    # 079:RF-29: lo que se confunde, solo en desarrollo, para saber qué mirar en la siguiente ejecución.
    confundidas = ({'seleccion': af.confusiones(modelo, por_parte['seleccion']), 'calibracion': af.confusiones(modelo, por_parte['calibracion'])}
                   if cfg.afinar_capas else None)
    final = destino / 'alumno'
    _guardar_alumno(modelo, final, {'version': final.name, 'seleccion': elegido,
        'calibracion': calibracion, 'dataset_hash': meta['dataset_hash'], 'policy_hash': politica.hash})
    # 079:RF-45: decide la sellada nueva; un corpus anterior sin ella decide como entonces (070:RF-69, RF-72).
    prueba_sintetica = ([r for r in por_parte['prueba'] if r.get('conjunto') == CONJUNTO_079]
                        or [r for r in por_parte['prueba'] if r.get('conjunto') == CONJUNTO_SELLADO]
                        or [r for r in por_parte['prueba'] if r['quality'] != 'gold_human'
                            and r.get('conjunto') != ordenes_maestro_085.CONJUNTO])
    sinteticas = evaluar_alumno(modelo, prueba_sintetica)
    humanas = evaluar_alumno(modelo, filas_humanas)
    bloque_cruzada = None
    if validacion is not None:
        # 075:RF-30: el modelo final ya leyó estas órdenes: su medida se da, y no decide.
        final_humanas = {**humanas, 'independiente': False, 'decide': False}
        # 075:RF-21: decide la agregada fuera de grupo; sin medida, «sin evaluación humana» (RF-9).
        humanas = evaluar_alumno(validacion.medida, filas_humanas) if validacion.medida is not None else {'ejemplos': 0}
        bloque_cruzada = {**validacion.informe, 'humanas_modelo_final': final_humanas,
                          'humanas_fuera_de_grupo': {k: humanas[k] for k in ('acierto_tarea', 'f1_datos', 'ejemplos') if k in humanas},
                          'por_tarea': vc.resumen_por_tarea(humanas.get('familias') or {}, validacion.por_tarea,
                                                            acierto_minimo=.98, f1_minimo=.95) or validacion.por_tarea}
    filas_historicas = [r for r in por_parte['prueba'] if es_historica(r) and r['quality'] != 'gold_human']
    historica = {'huella': (meta.get('prueba_historica') or {}).get('huella'), 'decide': False,
                 'medida': evaluar_alumno(modelo, filas_historicas) if filas_historicas else None}
    filas_anterior = [r for r in por_parte['prueba'] if r.get('conjunto') == CONJUNTO_SELLADO]
    decide_anterior = bool(filas_anterior) and prueba_sintetica[0].get('conjunto') == CONJUNTO_SELLADO
    # 079:RF-46, RF-47: las dos selladas se informan, cada una con su huella; la anterior solo se compara.
    sellada_anterior = {**(meta.get('prueba_sellada') or {}), 'decide': decide_anterior,
                        'medida': evaluar_alumno(modelo, filas_anterior) if filas_anterior else None}
    # 070:RF-69, 079:RF-47: la sellada nueva con su medida, como la anterior; solo estaba en ``sinteticas``.
    filas_079 = [r for r in por_parte['prueba'] if r.get('conjunto') == CONJUNTO_079]
    decide_079 = bool(filas_079) and prueba_sintetica[0].get('conjunto') == CONJUNTO_079
    sellada_079 = ({**(meta.get('prueba_sellada_079') or {}), 'decide': decide_079,
                    'medida': sinteticas if decide_079 else evaluar_alumno(modelo, filas_079)}
                   if filas_079 else meta.get('prueba_sellada_079'))
    selladas_nuevas = medir_selladas_nuevas(modelo)                                            # 070:RF-85
    rechazo = medir_rechazo(modelo, reservados) if reservados else None
    cobertura = cobertura_por_umbral(modelo, prueba_sintetica)
    # 085:RF-17, RF-18: la tercera cifra, aparte de humanas y sintéticas, con su denominador y por tarea.
    filas_maestro = [r for r in por_parte['prueba'] if r.get('conjunto') == ordenes_maestro_085.CONJUNTO]
    examen_maestro = {**evaluar_alumno(modelo, filas_maestro), 'conjunto': ordenes_maestro_085.CONJUNTO,
                      'no_son_humanas': True} if filas_maestro else None
    # Sin examen del maestro la llamada es la de antes de la 085: decide como entonces.
    extra = ({'maestro': examen_maestro, 'humanas_distintas': meta.get('ordenes_humanas_independientes')}
             if examen_maestro else {})
    completa = decidir_promocion(sinteticas, humanas, sinteticas['familias'], _referencia_activa(prueba_sintetica), rechazo, **extra)
    en_uso = _medir_en_uso(prueba_sintetica, filas_humanas, reservados)
    # 069:RF-35: decide la puerta sobre lo que ejecuta solo; la de todas las órdenes queda para comparar.
    selectiva = {'sinteticas': medir_selectiva(modelo, prueba_sintetica, modelo.umbral),
                 'humanas': medir_selectiva(modelo, filas_humanas, modelo.umbral) if filas_humanas else None,
                 'maestro': medir_selectiva(modelo, filas_maestro, modelo.umbral) if filas_maestro else None}
    decide = 'maestro' if (completa.get('puerta_ordenes') or {}).get('conjunto') == ordenes_maestro_085.ORIGEN else 'humanas'
    # Lo que cuenta la de todas (humanas, conjunto que decide) se conserva; el veredicto es el de la selectiva.
    # 069:RF-39: la medida de las humanas que se informa (fuera de grupo con validación cruzada) frente al modelo en uso.
    medidor_humanas = validacion.medida if validacion is not None and validacion.medida is not None else modelo
    no_regresion = no_regresion_humanas(medidor_humanas, filas_humanas, en_uso)
    # 069:RF-39: lo que este candidato acertó fuera de muestra, orden por orden, y las que vio al entrenar, para que
    # cuando sea el modelo en uso se le compare con su medida honesta y no con la de lo que leyó.
    vistas = sorted({clave_humana(r['texto']) for r in (validacion.entrenables if validacion is not None else ())})
    fuera = (filas_humanas if validacion is None or validacion.medida is not None
             else [r for r in filas_humanas if clave_humana(r['texto']) not in set(vistas)])
    humanas_por_orden = {'origen': ('sin_humanas_en_entrenamiento' if validacion is None else
                                    'fuera_de_grupo' if validacion.medida is not None else 'sin_las_vistas'),
                         'aciertos': _por_orden(medidor_humanas, fuera), 'vistas_al_entrenar': vistas}
    decision = {**completa, **decidir_selectiva(selectiva, decide, sinteticas, en_uso, rechazo, no_regresion),
                'puerta_completa': {k: completa.get(k) for k in ('status', 'gates', 'fallos')}}
    if validacion is not None:
        decision['tareas_sin_independencia'] = {t: d['motivo'] for t, d in validacion.por_tarea.items()     # 075:RF-26
                                                if d['estado'] == 'sin_independencia'}
        if validacion.medida is None:
            decision['fallos'].append(f"validación cruzada sin medir: {validacion.informe['motivo']}")
    regla_ollama = medir_regla_ollama(modelo, por_parte['seleccion'], reservados)                           # 075:RF-42
    funcionamiento = ensayar_funcionamiento(modelo)
    if not funcionamiento['ok']:
        decision['gates']['approved'] = False
        decision['fallos'].append('el ensayo de funcionamiento no pasó completo')
        if decision['status'] == 'PROMOVIDO':
            decision['status'] = 'RECHAZADO'
    textos = [r['texto'] for r in por_parte['seleccion'][:3]]
    esperado = [modelo.predecir(t) for t in textos]
    (final / 'readback.json').write_text(json.dumps({'textos': textos, 'predicciones': esperado}, ensure_ascii=False), encoding='utf-8')
    del modelo
    tr.modulo_torch().cuda.empty_cache()
    herramienta = raiz_programa() / 'tools/asistente_destilar.py'
    # Abrir el codificador tardó hasta 70 s con el equipo ocupado (2026-11-02): 120 s se quedaban justos.
    smoke = reabrir_en_subproceso([sys.executable, str(herramienta), 'verificar', '--modelo', str(final.resolve())], timeout_s=300.)
    if not smoke['ok']:
        decision = {'status': 'ERROR_ENTORNO', 'gates': {'approved': False}, 'fallos': ['falló reapertura en proceso nuevo']}
    from ...dominio.runtime_paths import ruta_vecina

    # 065:RF-29: con el almacén del asistente, el registro de su tipo (modelos/); con otra carpeta, dentro de ella.
    reg = RegistroModelo(registro or ruta_vecina(destino, ('_asistente',), ('_asistente', 'model_registry')))
    candidato = reg.registrar_candidato('transformer', model_manifest={
        'metodo': elegido['metodo'], 'maestro': MAESTRO, 'cfg_base': asdict(cfg),
        'cfg_elegida': json.loads((final / 'modelo.json').read_text(encoding='utf-8'))['cfg'],
        'policy_hash': politica.hash, 'training_completed': True, 'semillas': list(semillas)},
        dataset_manifest=protocolo, metrics={'sinteticas': sinteticas, 'humanas': humanas,
        'seleccion': candidatos, 'calibracion': calibracion, 'funcionamiento': funcionamiento,
        'rechazo': rechazo, 'cobertura': cobertura, 'en_uso': en_uso, 'prueba_historica': historica,
        'prueba_sellada': sellada_anterior, 'prueba_sellada_079': sellada_079, 'selladas_nuevas': selladas_nuevas,
        'examen_maestro': examen_maestro, 'humanas_por_orden': humanas_por_orden,
        'validacion_cruzada': bloque_cruzada, 'regla_ollama': regla_ollama, 'regla_elegida': regla_elegida,
        'confusiones': confundidas},
        decision=decision, smoke_reload=smoke, artifacts=[final / n for n in ('pesos.pt', 'modelo.json', 'readback.json')])
    # La activación es una operación explícita del registro, no un efecto del ensayo: la hace quien
    # lanza el reentrenamiento con ``modelos_en_uso.aplicar_decision`` (067:RF-20).
    reporte = {'schema_version': 1, 'training_completed': True, 'entrenado': True,
        'status': decision['status'], 'promovido': False, 'decision': decision,
        'denominadores': meta.get('denominadores'),                                       # 068:RF-29, 047:RF-13
        'rechazo': rechazo, 'cobertura': cobertura, 'modelo_en_uso': en_uso,              # 069:RF-20, RF-27
        'prueba_sellada': sellada_anterior, 'prueba_historica': historica,                # 070:RF-72, 079:RF-46
        'prueba_sellada_079': sellada_079, 'humanas_por_orden': humanas_por_orden,       # 079:RF-45, RF-47; 069:RF-39
        'selladas_nuevas': selladas_nuevas,                                                # 070:RF-85
        'elegido': elegido, 'candidato': candidato, 'sinteticas': sinteticas, 'humanas': humanas,
        'examen_maestro': examen_maestro,                                                  # 085:RF-17
        'tres_cifras': tres_cifras(humanas, examen_maestro, sinteticas),
        'smoke_reload': smoke, 'funcionamiento': funcionamiento,
        'validacion_cruzada': bloque_cruzada, 'regla_ollama': regla_ollama, 'regla_elegida': regla_elegida,
        'confusiones': confundidas, 'calibracion': calibracion, 'duracion_s': time.monotonic() - inicio}
    publicar_duradero(destino / 'decision.json', json.dumps(reporte, ensure_ascii=False, indent=2, allow_nan=False))
    return reporte


#: 113:RF-18: lo que viaja a Colab del corpus del intérprete. Solo lo que entrena y lo que elige el candidato; la
#: calibración, la prueba (las selladas y las órdenes humanas) y los mensajes reservados del rechazo se quedan aquí, y
#: con ellos se examina al volver (RF-6, RF-20).
SCHEMA_COLAB = 'csg-corpus-interprete-colab-v1'
PARTES_COLAB = ('entrenamiento', 'seleccion')
#: 113:RF-18: los datos que nombran algo del operador o de sus clientes (proyectos, SED, SET, casos, estudios y rutas
#: de su disco). Los códigos de la red (alimentadores y sistema) van tal cual, como en el grafo de la MADRL, y las
#: cifras, periodos y años también: es lo que el intérprete aprende a extraer.
TIPOS_SEUDONIMO = frozenset({'proyecto', 'sed', 'set', 'caso', 'estudio', 'ruta'})


def seudonimo(texto: str, sal: bytes) -> str:
    """El mismo nombre da siempre el mismo seudónimo, con la misma forma y longitud (113:RF-18).

    La forma importa: el codificador ve en «AB101» o «D:/datos» lo que delata un código o una ruta
    (``rasgos_de_forma``), así que una letra sigue siendo letra, una cifra cifra y los separadores no cambian. La
    misma longitud deja intactos los demás datos de la frase. Sin la sal, que no sale del equipo, no se puede volver
    del seudónimo al nombre probando nombres.
    """
    bloque = hashlib.sha256(sal + texto.encode('utf-8')).digest()
    flujo = bloque
    while len(flujo) < len(texto):
        bloque = hashlib.sha256(bloque).digest()
        flujo += bloque
    salida = []
    for c, b in zip(texto, flujo):
        if c.isdigit():
            salida.append(str(b % 10))
        elif c.isalpha():
            letra = chr(ord('a') + b % 26)
            salida.append(letra.upper() if c.isupper() else letra)
        else:
            salida.append(c)
    return ''.join(salida)


#: 113:RF-21: la razón social escrita sin puntos («Inventado SA»), que ``sin_nombres`` solo reconoce con ellos
#: («S.A.»). En el ensayo del 2026-11-27 una orden confirmada inventada, «carga la fuente de la empresa Inventado SA»,
#: la sacaba entera; las órdenes del operador se escriben así. Solo para lo que sale a Colab: el corpus de redacción
#: (072) conserva su anonimización y sus huellas.
_RAZON_SOCIAL_SIN_PUNTOS = re.compile(r'(?<!\w)(?:[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ&-]*\s+){1,5}'
                                      r'(?:SA|SAA|SAC|SRL|EIRL|S\.?A\.?C|S\.?R\.?L)(?!\w)')


#: 113:RF-22: el nombre de un lugar que sigue a su clase («el fundo Santa Rosa», «calle Lima», «centro poblado …»), que
#: el catálogo no conoce porque no es de la red. El 2026-11-28 una orden confirmada real, «…para 800 kW en el fundo
#: Santa Rosa», salía entera hacia Colab. Se ocultan hasta tres palabras tras la clase, escritas con mayúscula o no,
#: hasta una palabra de enlace o una cifra; la clase se conserva para que la orden siga diciendo lo mismo.
_CLASES_DE_LUGAR = (r'fundo|hacienda|predio|caser[ií]o|centro\s+poblado|c\.\s*p\.|urbanizaci[oó]n|urb\.|'
                    r'asentamiento(?:\s+humano)?|aa\.?\s*hh\.?|anexo|calle|jir[oó]n|jr\.|avenida|av\.|pasaje|psje\.|'
                    r'comunidad(?:\s+campesina)?|parcela|lote|granja|establo|agr[ií]cola|minera')
_FIN_DE_LUGAR = (r'para|con|en|y|o|que|por|a|al|se|su|sus|kw|kva|mw|kv|sobre|desde|hasta|cerca|junto|tiene|es|son|'
                  r'esta|está|hay|no|del\s+alimentador|alimentador|sed|set|barra|tramo')
_PALABRA = rf'(?!(?:{_FIN_DE_LUGAR}|de|del|la|el|los|las)(?!\w))[^\W\d_][\w-]*'
#: El nombre: un artículo opcional, una palabra y hasta tres más, unidas o no por «de», «del», «de la», «de los»…
#: («Hacienda El Carmen», «San José de los Molinos»); para en una palabra de enlace, una cifra o la red.
_LUGAR = re.compile(rf'(?i)(?<!\w)((?:{_CLASES_DE_LUGAR})\s+)'
                    rf'((?:(?:el|la|los|las)\s+)?{_PALABRA}'
                    rf'(?:\s+(?:(?:de|del)(?:\s+(?:la|los|las|el))?\s+)?{_PALABRA}){{0,3}})')


def _sin_lugares(texto: str) -> str:
    """113:RF-22: «fundo Santa Rosa» → «fundo ‹lugar›», conservando el espacio que seguía al nombre."""
    return _LUGAR.sub(lambda m: m.group(1) + '‹lugar›', texto)


#: 113:RF-65: un proyecto de DIgSILENT con la forma con que lo nombra el conversor (``AAAAMMDD-HHMMSS_…``). El
#: 2026-11-28 «en esta 2026…_CA101 cuando se redujo la carga», una charla del operador, salía entera hacia Colab: no es
#: un dato de la frase y el catálogo del espacio solo conoce los proyectos del suyo.
_PROYECTO_DEL_CONVERSOR = re.compile(r'(?<![\w-])\d{8}-\d{6}_[\w-]+')
#: 113:RF-66: lo que sigue a una carpeta («…y subcarpeta ‹empresa› VNRGIS busca ahí»), que delata la empresa o el
#: nombre de los datos; el mismo 2026-11-28 salían así. Hasta cuatro palabras, hasta una de enlace o una cifra.
_FIN_DE_CARPETA = rf'{_FIN_DE_LUGAR}|dentro|busca|buscar|ah[ií]|donde|d[oó]nde'
_PALABRA_DE_CARPETA = rf'(?!(?:{_FIN_DE_CARPETA}|de|del|la|el|los|las)(?!\w))[^\W\d_][\w.-]*'
_CARPETA = re.compile(rf'(?i)(?<!\w)((?:sub\s*)?carpeta\s+|directorio\s+)'
                      rf'({_PALABRA_DE_CARPETA}(?:\s+{_PALABRA_DE_CARPETA}){{0,3}})')


def _sin_proyectos_ni_carpetas(texto: str) -> str:
    """113:RF-65, RF-66: «2026…_CA101» → «‹proyecto›» y «subcarpeta Datos Norte» → «subcarpeta ‹carpeta›»."""
    texto = _PROYECTO_DEL_CONVERSOR.sub('‹proyecto›', texto)
    return _CARPETA.sub(lambda m: m.group(1) + '‹carpeta›', texto)


#: 113:RF-18, RF-64: las categorías del vocabulario que salen tal cual a Colab y no entran en el catálogo del espacio.
SALEN_TAL_CUAL = frozenset({'sistema', 'zonal', 'alimentador', 'alimentadores'})


def nombres_para_colab(vocabulario: dict | None, *, empresa: Sequence[str] = ()) -> list[str]:
    """113:RF-21, RF-64: los nombres del espacio que se ocultan en el texto libre que sale a Colab.

    Los de las categorías que se seudonimizan como dato (RF-21) y, desde el 2026-11-28, el catálogo del espacio con que
    se sella la redacción (072:RF-73): la empresa del perfil activo y su vocabulario. Ese día el intérprete sacaba el
    nombre de la empresa en una charla del operador porque solo conocía los primeros.
    """
    from .corpus_redaccion import construir_catalogo
    vocabulario = vocabulario or {}
    nombres = [str(v) for k in sorted(TIPOS_SEUDONIMO) for v in (vocabulario.get(k) or ())]
    # El sistema y la zonal salen tal cual (RF-18): son el dato que aprende a leer el intérprete. Ocultarlos también
    # en la charla dejó, en el ensayo del 2026-11-28, dos órdenes iguales que solo se distinguían por su sistema.
    catalogo, _resumen = construir_catalogo(empresa=[e for e in empresa if str(e or '').strip()],
                                            vocabulario={k: v for k, v in vocabulario.items()
                                                         if str(k).lower() not in SALEN_TAL_CUAL})
    return nombres + [n for v in catalogo.values() for n in v]


def fila_sin_nombres(r: dict, sal: bytes, catalogo=None) -> dict:
    """113:RF-18: la fila con los nombres ocultos y sus datos en su sitio; su identidad, la de la fila nueva.

    El texto fuera de los datos pasa por ``sin_nombres`` (072:RF-49), que cambia su longitud; por eso la frase se
    rehace trozo a trozo y cada dato se desplaza con lo que cambió antes de él. Un dato de tipo «texto» también pasa
    por ``sin_nombres``; los que nombran algo se seudonimizan; los demás quedan como están.
    """
    from .corpus_redaccion import sin_nombres as _sin_nombres

    def sin_nombres(trozo: str, cat) -> str:
        # El proyecto primero: el catálogo vería en él un alimentador suelto y dejaría la fecha a la vista (RF-65).
        trozo = _sin_proyectos_ni_carpetas(trozo)
        return _sin_proyectos_ni_carpetas(
            _sin_lugares(_RAZON_SOCIAL_SIN_PUNTOS.sub('‹empresa›', _sin_nombres(trozo, cat))))

    texto = r['texto']
    grupos: list[list] = []                 # datos que se pisan se tratan juntos: un trozo, varios datos
    for a, b, tipo in sorted(tuple(d) for d in r.get('datos') or ()):
        if grupos and a < grupos[-1][1]:
            grupos[-1][1] = max(grupos[-1][1], b)
            grupos[-1][2].append((a, b, tipo))
        else:
            grupos.append([a, b, [(a, b, tipo)]])
    piezas, datos, largo, pos = [], [], 0, 0
    for ini, fin, dentro in grupos:
        fuera = sin_nombres(texto[pos:ini], catalogo)
        piezas.append(fuera)
        largo += len(fuera)
        trozo = texto[ini:fin]
        if len(dentro) == 1 and dentro[0][2] == 'texto':
            trozo = sin_nombres(trozo, catalogo)
            datos.append([largo, largo + len(trozo), 'texto'])
        else:
            if any(tipo in TIPOS_SEUDONIMO for _a, _b, tipo in dentro):
                trozo = seudonimo(trozo, sal)
            datos += [[largo + a - ini, largo + b - ini, tipo] for a, b, tipo in dentro]
        piezas.append(trozo)
        largo += len(trozo)
        pos = fin
    piezas.append(sin_nombres(texto[pos:], catalogo))
    nueva = {k: v for k, v in r.items() if k != 'record_id'}
    nueva.update(texto=''.join(piezas), datos=datos)
    nueva['record_id'] = huella(nueva)
    return nueva


#: 113:RF-21: las órdenes humanas de la validación cruzada de la 070, cuando el operador la pide en Colab.
ARCHIVO_CONFIRMADAS = 'confirmadas.json'


#: 113:RF-21: el catálogo de nombres con que se ocultó el paquete; se queda junto al corpus completo, en el equipo.
ARCHIVO_CATALOGO = 'catalogo_colab.json'


def catalogo_colab(filas: Sequence[dict], nombres: Sequence[str] = ()) -> list[str]:
    """113:RF-21: los nombres que ``sin_nombres`` debe ocultar también fuera de los datos de una frase.

    En el ensayo del 2026-11-27 «carga la fuente de Zafiro», una orden confirmada, sacaba el nombre del proyecto
    «Granja Solar Zafiro» en el texto libre: no era un dato de esa frase y ``sin_nombres`` sin catálogo no lo conoce.
    Por eso entran los nombres del espacio (``nombres``, del vocabulario), los de los datos de las órdenes humanas y
    cada palabra con mayúscula de cuatro letras o más de ellos. Los nombres que inventa el generador no son de nadie y
    no entran: con ellos el catálogo tendría miles de nombres y nada que proteger.
    """
    base = {str(n).strip() for n in nombres if str(n).strip()}
    base |= {r['texto'][a:b].strip() for r in filas if r.get('quality') == 'gold_human'
             for a, b, tipo in r.get('datos') or () if tipo in TIPOS_SEUDONIMO}
    palabras = {w for n in base for w in re.findall(r'\w+', n) if len(w) >= 4 and w[0].isupper()}
    return sorted(base | palabras)


def leer_catalogo_colab(corpus: Path) -> list[str] | None:
    ruta = Path(corpus) / ARCHIVO_CATALOGO
    return json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else None


def _sin_record_id(fila: dict) -> dict:
    return {k: v for k, v in fila.items() if k != 'record_id'}


def exportar_para_colab(corpus: Path, destino: Path, *, sal: bytes, nombres: Sequence[str] = (),
                        con_confirmadas: Sequence[str] | None = None) -> dict:
    """113:RF-18: del corpus integral, el que se empaqueta para Colab: entrenamiento y selección, sin nombres.

    El corpus completo se valida antes de partirlo, con la misma política con que se entrena aquí, y su huella va en
    el manifiesto: al volver, la puerta local solo examina con ese mismo corpus (RF-20).

    Con ``con_confirmadas`` (las fijas de prueba que la vía local también veda, 075:RF-28), salen además las órdenes
    humanas de la validación cruzada, que el usuario autorizó el 2026-11-27 (113:RF-21): sin nombres, con los mismos
    seudónimos, y con lo que entrena de cada una ya decidido aquí, porque el filtro compara con los textos de las
    pruebas selladas y esos no salen.
    """
    from . import validacion_cruzada as vc
    filas, meta = leer_corpus(corpus)
    particionar_registros(filas, PoliticaEvaluacion(modo='agente'))
    catalogo = catalogo_colab(filas, nombres)
    from ...dominio.util import write_json_atomic
    write_json_atomic(Path(corpus) / ARCHIVO_CATALOGO, catalogo)          # 001:RF-5
    # Dos erratas de una misma charla quedan iguales al ocultar lo que nombran («comparte la carpeta publicada» y
    # «…publocada», ensayo del 2026-11-28, RF-66): viaja una sola, la de entrenamiento si una lo es, para que la
    # selección no repita un texto que se entrena. Muchas iguales sí delatan una sal o un catálogo mal puestos.
    viajan, vistas, iguales = [], set(), 0
    orden = sorted((r for r in filas if r['particion'] in PARTES_COLAB),
                   key=lambda r: PARTES_COLAB.index(r['particion']))
    for r in orden:
        nueva = fila_sin_nombres(r, sal, catalogo)
        if nueva['record_id'] in vistas:
            iguales += 1
            continue
        vistas.add(nueva['record_id'])
        viajan.append(nueva)
    if iguales > max(1, len(orden) // 100):
        raise ValueError(f'{iguales} filas quedaron iguales al ocultar sus nombres: revise la sal o el catálogo')
    manifiesto = {
        'schema_version': 1, 'schema': SCHEMA_COLAB, 'dataset_hash': huella(viajan),
        'corpus_completo': meta['dataset_hash'], 'partes': list(PARTES_COLAB),
        'filas': {p: sum(r['particion'] == p for r in viajan) for p in PARTES_COLAB}, 'iguales_al_ocultar': iguales,
        'particiones': {p: sorted(r['record_id'] for r in viajan if r['particion'] == p) for p in PARTES_COLAB},
        'anonimizacion': {'seudonimos': sorted(TIPOS_SEUDONIMO), 'texto_libre': 'sin_nombres (072:RF-49)',
                          'tal_cual': 'alimentadores, sistema, cifras, periodos y años'},
        'quedan_en_el_equipo': ['calibracion', 'prueba', 'mensajes reservados del rechazo']}
    confirmadas = None
    if con_confirmadas is not None:
        humanas = [r for r in filas if r['particion'] == 'prueba' and r['quality'] == 'gold_human']
        if not humanas:
            raise ValueError('el corpus no tiene órdenes humanas confirmadas para la validación cruzada')
        prep = vc.preparar_confirmadas(humanas, _vedadas_de(filas, leer_reservados(corpus, meta), con_confirmadas))
        entrenan = {r['record_id'] for r in prep['entrenables']}
        confirmadas = []
        for r in humanas:
            variantes = [_sin_record_id(fila_sin_nombres({'texto': e.texto, 'tarea': e.tarea,
                                                          'datos': [list(d) for d in e.datos]}, sal, catalogo))
                         for e in prep['con_variantes'].get(r['record_id'], ())]
            confirmadas.append({'fila': fila_sin_nombres(r, sal, catalogo), 'entrena': r['record_id'] in entrenan,
                                'variantes': variantes})
        manifiesto['confirmadas'] = {'huella': huella(confirmadas), 'ordenes': len(confirmadas),
                                     'entrenan': len(entrenan), 'variantes_apartadas': prep['variantes_vedadas'],
                                     'autorizacion': 'usuario, 2026-11-27: «sí, autorizo que salgan anonimizadas a Colab»'}
        manifiesto['quedan_en_el_equipo'] = ['calibracion', 'pruebas selladas', 'mensajes reservados del rechazo']
    destino = Path(destino)
    if destino.exists() and any(destino.iterdir()):
        raise ValueError(f'{destino}: ya tiene ficheros; use otra carpeta para otro corpus')
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, datos in (('corpus.json', viajan), ('dataset_manifest.json', manifiesto),
                          *(((ARCHIVO_CONFIRMADAS, confirmadas),) if confirmadas is not None else ())):
        # 001:RF-5: cada fichero se publica entero o no se publica (Drive sincroniza lo que ve).
        publicar_duradero(destino / nombre,
                          json.dumps(datos, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
    return manifiesto


def _nombre_de_carpeta(ruta: str) -> str:
    """El último tramo de una ruta de Colab (``/content/...``) o de este equipo (``D:\\...``)."""
    return [p for p in ruta.replace('\\', '/').split('/') if p][-1]


def _confirmadas_de_colab(dataset: Path, meta: dict) -> tuple[list[dict], dict]:
    """113:RF-21: las confirmadas del paquete, con su huella, y lo que entrena de cada una tal como se decidió aquí."""
    ruta = Path(dataset) / ARCHIVO_CONFIRMADAS
    if 'confirmadas' not in meta or not ruta.is_file():
        raise ValueError('la validación cruzada en Colab pide un paquete preparado con --validacion-cruzada')
    confirmadas = json.loads(ruta.read_text(encoding='utf-8'))
    if huella(confirmadas) != meta['confirmadas']['huella']:
        raise ValueError(f'{ARCHIVO_CONFIRMADAS} no coincide con su huella')
    humanas = [c['fila'] for c in confirmadas]
    prep = {'entrenables': [c['fila'] for c in confirmadas if c['entrena']],
            'apartadas': [c['fila'] for c in confirmadas if not c['entrena']],
            'con_variantes': {c['fila']['record_id']: [Ejemplo(v['texto'], v['tarea'], [tuple(d) for d in v['datos']])
                                                       for v in c['variantes']] for c in confirmadas if c['entrena']},
            'variantes_vedadas': meta['confirmadas']['variantes_apartadas']}
    return humanas, prep


ARCHIVO_VALIDACION_COLAB = 'validacion_colab.json'


def entrenar_para_colab(dataset: Path, destino: Path, *, cfg=None, semillas=(11,), log=print,
                        validacion_cruzada: bool = False) -> dict:
    """113:RF-19: en Colab, los candidatos y el elegido por la selección, igual que en el equipo, y nada más.

    No calibra, no mide pruebas ni registra: eso lo hace la puerta local con lo que no salió (RF-20). Un corpus que
    trajera otra partición se rechaza antes de abrir la GPU. Con ``validacion_cruzada`` (113:RF-21) hace además las
    vueltas de la 075 con las confirmadas del paquete y deja lo que dijo cada vuelta de las órdenes que no vio.
    """
    filas, meta = leer_corpus(dataset)
    if meta.get('schema') != SCHEMA_COLAB:
        raise ValueError(f'{dataset}: no es un corpus del intérprete preparado para Colab')
    otras = sorted({r['particion'] for r in filas} - set(PARTES_COLAB))
    if otras:
        raise ValueError(f'el corpus para Colab trae {", ".join(otras)}, que no salen del equipo')
    humanas, prep = _confirmadas_de_colab(dataset, meta) if validacion_cruzada else (None, None)
    politica = PoliticaEvaluacion(modo='agente', semillas=tuple(semillas))
    fase = _entrenar_y_elegir(filas, meta, politica, meta['particiones'], destino, cfg=cfg, semillas=semillas,
                              log=log, validacion_cruzada=validacion_cruzada, predicciones=True)
    elegido = fase['elegido']
    if validacion_cruzada:
        validacion, elegido = _con_confirmadas(fase, humanas, politica, meta, log, preparadas=prep)
        publicar_duradero(Path(destino) / ARCHIVO_VALIDACION_COLAB, json.dumps({
            'elegido': {**elegido, 'path': _nombre_de_carpeta(elegido['path'])}, 'informe': validacion.informe,
            'por_tarea': validacion.por_tarea, 'entrenables': [r['record_id'] for r in validacion.entrenables],
            'predicciones': validacion.medida.predicciones if validacion.medida is not None else None},
            ensure_ascii=False, indent=2, default=float))
    fase['cache'].filas.clear()
    resumen = {'schema_version': 1, 'training_completed': True, 'entrenado': True, 'promovido': False,
               'status': 'PENDIENTE_PUERTA_LOCAL', 'elegido': {**elegido, 'path': _nombre_de_carpeta(elegido['path'])},
               'corpus_completo': meta['corpus_completo'], 'validacion_cruzada': validacion_cruzada,
               'seleccion': [{**c, 'path': _nombre_de_carpeta(c['path'])} for c in fase['candidatos']],
               'duracion_s': time.monotonic() - fase['inicio']}
    publicar_duradero(Path(destino) / 'resumen_colab.json', json.dumps(resumen, ensure_ascii=False, indent=2))
    return resumen


class FueraDeGrupoColab:
    """113:RF-21: lo que dijo en Colab de cada confirmada el modelo que no la vio, leído aquí con el texto real.

    En Colab cada orden se vio con sus seudónimos; aquí se busca por el texto real y cada dato que coincide con el
    seudónimo de un dato de esa orden se devuelve con su valor real, así que se mide con el mismo código que la vía
    local y frente a las mismas confirmadas.
    """

    def __init__(self, predicciones: dict, humanas: Sequence[dict], sal: bytes, catalogo=None):
        self._por_texto = {}
        for r in humanas:
            a = fila_sin_nombres(r, sal, catalogo)
            valores = {normalizar(a['texto'][x:y]).strip(): r['texto'][c:d]
                       for (c, d, _t), (x, y, _u) in zip(r['datos'], a['datos'], strict=True)}
            self._por_texto[r['texto']] = (a['texto'], valores)
        faltan = [t for t, (anonimo, _v) in self._por_texto.items() if anonimo not in predicciones]
        if faltan:
            raise ValueError(f'{len(faltan)} confirmadas de este corpus no las midió Colab: el paquete es de otras')
        self._predicciones = predicciones

    def predecir(self, texto: str) -> dict:
        anonimo, valores = self._por_texto[texto]
        p = dict(self._predicciones[anonimo])
        p['datos'] = {t: [{**d, 'valor': valores.get(normalizar(d['valor']).strip(), d['valor'])} for d in ds]
                      for t, ds in (p.get('datos') or {}).items()}
        return p


def examinar_de_colab(candidato: Path, corpus: Path, destino: Path, *, registro: Path | None = None,
                      sal: bytes | None = None) -> dict:
    """113:RF-20: el candidato de Colab, examinado y registrado aquí como uno entrenado aquí.

    ``candidato`` es la carpeta que dejó :func:`entrenar_para_colab`; ``corpus`` el completo de este equipo, del que
    salió el paquete. Lo que no se pudo medir en Colab (calibración, selladas, humanas, rechazo, no regresión y
    reapertura) se mide con :func:`_examinar`, la misma de la vía local. Con validación cruzada (113:RF-21), la medida
    fuera de grupo de las confirmadas es la de Colab, leída con la ``sal`` de este equipo.
    """
    from . import codificador_ordenes as co
    from . import validacion_cruzada as vc
    candidato = Path(candidato)
    protocolo = json.loads((candidato / 'protocolo.json').read_text(encoding='utf-8'))
    filas, meta = leer_corpus(corpus)
    if (protocolo.get('dataset') or {}).get('corpus_completo') != meta['dataset_hash']:
        raise ValueError('el candidato se entrenó con el paquete de otro corpus: examínelo con el corpus del que '
                         'salió su paquete')
    semillas = tuple(protocolo['semillas'])
    politica = PoliticaEvaluacion(modo='agente', semillas=semillas)
    if politica.hash != protocolo.get('policy_hash'):
        raise ValueError('el candidato se eligió con otra política de evaluación')
    particiones = particionar_registros(filas, politica)
    por_parte = {p: [r for r in filas if r['particion'] == p] for p in PARTES}
    elegido = json.loads((candidato / 'ganador_seleccion.json').read_text(encoding='utf-8'))
    validacion = None
    ruta_vc = candidato / ARCHIVO_VALIDACION_COLAB
    if ruta_vc.is_file():
        if sal is None:
            raise ValueError('el candidato trae validación cruzada: hace falta la sal de este equipo para leerla')
        datos = json.loads(ruta_vc.read_text(encoding='utf-8'))
        humanas = [r for r in por_parte['prueba'] if r['quality'] == 'gold_human']
        catalogo = leer_catalogo_colab(corpus)
        medida = (FueraDeGrupoColab(datos['predicciones'], humanas, sal, catalogo)
                  if datos['predicciones'] is not None else None)
        por_id = {fila_sin_nombres(r, sal, catalogo)['record_id']: r for r in humanas}
        if not set(datos['entrenables']) <= set(por_id):
            raise ValueError('las confirmadas con que entrenó Colab no son las de este corpus')
        validacion = vc.Validacion(medida, None, datos['informe'], datos['por_tarea'],
                                   [por_id[i] for i in datos['entrenables']])
        elegido = datos['elegido']
    destino = Path(destino)
    if destino.exists() and any(destino.iterdir()):
        raise ValueError('se conserva una ejecución existente; use otro destino')
    destino.mkdir(parents=True, exist_ok=True)
    elegido = {**elegido, 'path': str((candidato / _nombre_de_carpeta(elegido['path'])).resolve())}
    candidatos = json.loads((candidato / 'seleccion.json').read_text(encoding='utf-8'))
    proto = {**protocolo, 'dataset': meta, 'dataset_colab': protocolo.get('dataset'),
             'particiones': asdict(particiones), 'entrenado_en': 'colab'}
    publicar_duradero(destino / 'protocolo.json', json.dumps(proto, ensure_ascii=False, indent=2))
    return _examinar(elegido, candidatos, por_parte, meta, leer_reservados(corpus, meta), destino,
                     cfg=co.Configuracion(**protocolo['cfg']), politica=politica, protocolo=proto, semillas=semillas,
                     registro=registro, validacion=validacion, inicio=time.monotonic())


def verificar_reapertura(carpeta: Path) -> dict:
    prueba = json.loads((Path(carpeta) / 'readback.json').read_text(encoding='utf-8'))
    if (not isinstance(prueba, dict) or not isinstance(prueba.get('textos'), list)
            or not isinstance(prueba.get('predicciones'), list) or not prueba['textos']
            or len(prueba['textos']) != len(prueba['predicciones'])):
        raise ValueError('predicciones de reapertura ausentes o incompatibles')
    modelo = cargar_alumno(carpeta)
    obtenidas = [modelo.predecir(t) for t in prueba['textos']]
    iguales = len(obtenidas) == len(prueba['predicciones']) and all(
        a['tarea'] == b['tarea'] and a['datos'] == b['datos'] and
        abs(a['confianza'] - b['confianza']) < 1e-6
        for a, b in zip(obtenidas, prueba['predicciones'], strict=True))
    return {'ok': iguales, 'dispositivo': str(next(modelo.red.parameters()).device),
            'ejemplos': len(obtenidas), 'proceso_nuevo': True}

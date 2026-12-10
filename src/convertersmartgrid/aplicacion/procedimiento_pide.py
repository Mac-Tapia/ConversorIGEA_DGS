"""El procedimiento del PIDE y del estudio de largo plazo, leído de su norma en la biblioteca normativa (072:RF-104 a
RF-113).

Por qué existe. El 2026-12-06 el usuario pidió que «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus
normativas» y precisó que la norma del PIDE es la «Norma Criterios y Metodología de Planificación para la Elaboración
del Plan de Inversión en Distribución Eléctrica (PIDE)», en prepublicación, y que la RM 428-2017-MEM/DM solo autoriza
publicarla. Hasta entonces la biblioteca solo registraba de ella el art. 1 de la RM; los años del estudio salían de
``config/pide_universal_2017.json`` y la web no enseñaba los pasos de la norma, sino los de sus propias pestañas.

Aquí todo sale de las reglas ``pide.anexo.*`` de la biblioteca (``config/normativa/pide_norma_criterios_2017.json``):
el horizonte, el año base, los años de la Tabla N° 1 y del detalle del PIDE, las etapas de los arts. 6.2 y 11.6, cada
paso con su artículo y sus formatos, y los nombres de los formatos del art. 18. Lo que la biblioteca no traiga es un
hueco con nombre, nunca un valor de reserva escrito aquí (P13).

Qué entrada del espacio necesita cada paso es decisión de producto (la norma la nombra en palabras: «modelo
calibrado», «históricos»), y va en :data:`ENTRADAS_DEL_PASO` con el numeral que la motiva.
"""
from __future__ import annotations

from typing import Any, Mapping

from ..dominio.registro_normativo import RegistroError, RegistroNormativo

PREFIJO_PASO = 'pide.anexo.procedimiento.'
PREFIJO_ARTICULO = 'pide.anexo.articulo.'
#: Las reglas del horizonte, con la clave que tiene en ``config/pide_universal_2017.json`` (``horizonte``).
CLAVES_HORIZONTE = {'ciclo_anios': 'pide.anexo.periodo_pide_anios',
                    'largo_plazo': 'pide.anexo.anios_alternativas_largo_plazo',
                    'detalle_pide': 'pide.anexo.anios_detalle_pide'}
CLAVE_ANIO_BASE = 'pide.anexo.anio_base'
CLAVE_HISTORICO = 'pide.anexo.historico_anios'
CLAVE_TABLA_1 = 'pide.anexo.tabla_1_anios'
CLAVE_HORIZONTE = 'pide.anexo.horizonte_anios'
CLAVE_FORMATOS = 'pide.anexo.formatos'
CLAVE_ETAPAS = {'largo_plazo': 'pide.anexo.etapas_largo_plazo', 'pide': 'pide.anexo.etapas_pide'}

#: Las entradas del espacio que pide cada paso (decisión de producto), con el numeral de la norma que la motiva.
#: ``opcional``: no la exige la norma; si falta, el paso sigue y se dice.
ENTRADAS_DEL_PASO: dict[str, tuple[tuple[str, bool, str], ...]] = {
    'mercado': (('demanda', False, 'art. 7.2: la información comercial de los últimos 10 años'),
                ('proyeccion', False, 'art. 7.4 y 7.8: la proyección de cada sistema (spec 031)'),
                ('cargas_nuevas', True, 'art. 7.5: los planes de crecimiento de grandes consumidores')),
    'diagnostico': (('proyecto_calibrado', False, 'art. 8.4: simulaciones con la demanda máxima del año base'),
                    ('interrupciones', True, 'art. 8.4 h) e i): interrupciones y confiabilidad (F06)')),
    'alternativas_largo_plazo': (('capex', False, 'art. 9.2: evaluación económica preliminar (costo/kW, costo/km)'),
                                 ('pide_aprobado', True, 'spec 116: las obras del PIDE aprobado vigente')),
    'formulacion_pide': (('obra_corto_plazo', True, 'decisión de producto (072:RF-33): parte de la obra inmediata'),
                         ('pide_aprobado', True, 'spec 116: las obras del PIDE aprobado vigente')),
    'evaluacion_tecnica': (('proyecto_calibrado', False, 'art. 13.1: flujos de carga de cada alternativa'),),
    'evaluacion_economica': (('capex', False, 'art. 14.1 a): costos de inversión de cada alternativa'),),
}
#: Cómo se nombra cada entrada en la web.
TITULO_ENTRADA = {'demanda': 'libros de demanda (cabecera y medidores)', 'proyeccion': 'proyección aceptada (031)',
                  'cargas_nuevas': 'cargas nuevas aplicadas', 'proyecto_calibrado': 'proyecto calibrado en «Sin proyecto»',
                  'interrupciones': 'histórico de interrupciones o estudio de confiabilidad',
                  'capex': 'libro CAPEX vigente', 'pide_aprobado': 'PIDE aprobado vigente (antecedente)',
                  'obra_corto_plazo': 'obra de corto plazo en «Con proyecto»'}


class ProcedimientoError(ValueError):
    """La biblioteca no trae una regla que el procedimiento necesita; el mensaje la nombra."""


def _regla(registro: RegistroNormativo, clave: str):
    try:
        return registro.regla(clave)
    except RegistroError as exc:
        raise ProcedimientoError(f'la biblioteca normativa no trae la regla {clave} de la norma del PIDE ({exc})') from exc


def _cita(rv) -> dict[str, Any]:
    return {'acto': rv.norma.acto, 'articulo': rv.regla.articulo_o_anexo, 'pagina': rv.regla.pagina,
            'lineas': rv.regla.lineas, 'estado': rv.estado, 'obligatoria': rv.obligatoria}


def horizonte_de_la_norma(registro: RegistroNormativo) -> dict[str, Any]:
    """072:RF-106: el horizonte con la forma de ``pide_universal_2017.json`` (``ciclo_anios``, ``largo_plazo``,
    ``detalle_pide``), leído de la biblioteca; ``citas`` dice de qué artículo sale cada uno."""
    out: dict[str, Any] = {'citas': {}}
    for campo, clave in CLAVES_HORIZONTE.items():
        rv = _regla(registro, clave)
        out[campo] = rv.regla.valor
        out['citas'][campo] = _cita(rv)
    return out


#: La etapa de ``pide_universal_2017.json`` de cada capítulo de la norma (cap. 2, largo plazo; cap. 3, PIDE).
ETAPA_DEL_CAPITULO = {1: 'general', 2: 'planeamiento_largo_plazo', 3: 'pide', 4: 'entrega'}


def metodologia_con_la_norma(metodologia: Mapping[str, Any], registro: RegistroNormativo) -> dict[str, Any]:
    """072:RF-106: la metodología del conversor con lo de la norma registrada en lugar de lo suyo: el horizonte, la
    fuente (acto y título) con su estado jurídico, y los artículos con su capítulo. Lo demás (obras, alternativas) es
    del conversor y se queda."""
    h = horizonte_de_la_norma(registro)
    articulos = []
    norma = None
    claves = sorted({r.clave for n in registro.normas.values() for r in n.reglas if r.clave.startswith(PREFIJO_ARTICULO)})
    for clave in claves:
        rv = _regla(registro, clave)
        norma = rv.norma
        v = rv.regla.valor
        articulos.append({'numero': int(v['numero']), 'titulo': v['titulo'],
                          'etapa': ETAPA_DEL_CAPITULO.get(int(v['capitulo']), 'general'), 'cita': _cita(rv)})
    if norma is None:
        raise ProcedimientoError(f'la biblioteca normativa no trae los artículos de la norma del PIDE ({PREFIJO_ARTICULO}*)')
    return {**metodologia, 'horizonte': {k: h[k] for k in CLAVES_HORIZONTE}, 'horizonte_citas': h['citas'],
            'estado_juridico': norma.estado_juridico, 'articulos': sorted(articulos, key=lambda a: a['numero']),
            'fuente': {'acto': norma.acto, 'titulo': norma.titulo, 'nota': norma.nota}}


def anios_del_estudio(registro: RegistroNormativo, anio_presentacion: int) -> dict[str, Any]:
    """072:RF-105: los años de calendario del estudio con el año de presentación: el año 00 (art. 7.2), el histórico
    (art. 7.2), los de la Tabla N° 1 (art. 7.8), los de las alternativas de largo plazo (art. 9.1) y los del detalle
    del PIDE (art. 11.2), cada uno con su cita."""
    base_rv = _regla(registro, CLAVE_ANIO_BASE)
    base = anio_presentacion + int(base_rv.regla.valor['desplazamiento_desde_presentacion'])
    hist = _regla(registro, CLAVE_HISTORICO)
    tabla = _regla(registro, CLAVE_TABLA_1)
    h = horizonte_de_la_norma(registro)
    horizonte = _regla(registro, CLAVE_HORIZONTE)

    def cal(rel):
        return [{'relativo': int(a), 'calendario': base + int(a)} for a in rel]

    return {'anio_presentacion': anio_presentacion, 'anio_base': base,
            'historico': {'desde': base - int(hist.regla.valor) + 1, 'hasta': base, 'cita': _cita(hist)},
            'horizonte_anios': horizonte.regla.valor, 'fin_horizonte': base + int(horizonte.regla.valor),
            'tabla_1': cal(tabla.regla.valor), 'largo_plazo': cal(h['largo_plazo']), 'detalle_pide': cal(h['detalle_pide']),
            'citas': {'anio_base': _cita(base_rv), 'tabla_1': _cita(tabla), 'horizonte': _cita(horizonte), **h['citas']}}


def anio_presentacion_siguiente(registro: RegistroNormativo, periodo_aprobado: str | None) -> int | None:
    """072:RF-107: el año de presentación del PIDE siguiente al aprobado vigente: el suyo más el periodo de fijación
    (art. 11.1, 4 años; el PIDE se presenta antes de cada fijación, art. 2.2). El periodo de un antecedente de PIDE es su
    año de presentación (``config/antecedentes.example.json``); uno que no empiece por un año no se adivina."""
    texto = str(periodo_aprobado or '').strip()
    if len(texto) < 4 or not texto[:4].isdigit():
        return None
    return int(texto[:4]) + int(_regla(registro, CLAVES_HORIZONTE['ciclo_anios']).regla.valor)


def pasos_de_la_norma(registro: RegistroNormativo) -> list[dict[str, Any]]:
    """072:RF-104: cada paso del procedimiento en su orden, con su etapa, su artículo y sus formatos (con el nombre que
    les da el art. 18). Sin ningún paso en la biblioteca, :class:`ProcedimientoError`."""
    nombres = _regla(registro, CLAVE_FORMATOS).regla.valor
    pasos = []
    claves = sorted({r.clave for n in registro.normas.values() for r in n.reglas if r.clave.startswith(PREFIJO_PASO)})
    for clave in claves:
        rv = _regla(registro, clave)
        v = rv.regla.valor
        pasos.append({'clave': clave[len(PREFIJO_PASO):], 'orden': int(v['orden']), 'etapa': v['etapa'],
                      'titulo': v['titulo'], 'articulo': rv.regla.articulo_o_anexo, 'cita': _cita(rv),
                      'cita_literal': rv.regla.cita_literal, 'interpretacion': rv.regla.interpretacion,
                      'formatos': [{'codigo': f, 'nombre': nombres.get(f)} for f in v.get('formatos') or []]})
    if not pasos:
        raise ProcedimientoError('la biblioteca normativa no trae los pasos del procedimiento del PIDE '
                                 f'({PREFIJO_PASO}*)')
    return sorted(pasos, key=lambda p: p['orden'])


def etapas_de_la_norma(registro: RegistroNormativo) -> dict[str, dict[str, Any]]:
    """Las etapas de los arts. 6.2 (largo plazo) y 11.6 (PIDE), en su orden, con su cita."""
    return {tipo: {'pasos': list(_regla(registro, clave).regla.valor), 'cita': _cita(_regla(registro, clave))}
            for tipo, clave in CLAVE_ETAPAS.items()}


def procedimiento(registro: RegistroNormativo, *, disponibles: Mapping[str, Mapping[str, Any] | None],
                  anio_presentacion: int | None = None, origen_anio: str | None = None,
                  tipo: str = 'pide') -> dict[str, Any]:
    """072:RF-104, RF-108, RF-109: la secuencia de la norma con el estado de cada paso para este espacio.

    ``disponibles``: por entrada (claves de :data:`TITULO_ENTRADA`), lo que hay en el espacio (``{'nombre': …}``) o
    ``None``. Un paso queda ``listo`` si tiene todas sus entradas obligatorias; si no, ``falta`` y dice cuáles. Con
    ``tipo='largo_plazo'`` solo van los pasos de su etapa (art. 6.2); con ``pide``, todos, porque el PIDE parte del
    estudio de largo plazo (art. 11.1).
    """
    pasos = pasos_de_la_norma(registro)
    if tipo == 'largo_plazo':
        pasos = [p for p in pasos if p['etapa'] == 'largo_plazo']
    for p in pasos:
        entradas, falta = [], []
        for clave, opcional, motivo in ENTRADAS_DEL_PASO.get(p['clave'], ()):
            hay = disponibles.get(clave)
            entradas.append({'clave': clave, 'titulo': TITULO_ENTRADA[clave], 'opcional': opcional, 'motivo': motivo,
                             'hay': bool(hay), 'detalle': (hay or {}).get('nombre')})
            if not hay and not opcional:
                falta.append(TITULO_ENTRADA[clave])
        p.update(entradas=entradas, falta=falta, estado='falta' if falta else 'listo')
    anios = anios_del_estudio(registro, anio_presentacion) if anio_presentacion else None
    norma = pasos[0]['cita'] if pasos else {}
    # Lo que lee el operador en la web no cita specs (la e2e F03 lo comprueba); la procedencia, la 116, queda aquí.
    huecos = [] if anio_presentacion else ['año de presentación (art. 7.2: el año 00 es el anterior): escríbalo, '
                                            'declárelo en el perfil o registre el PIDE aprobado vigente']
    return {'tipo': tipo, 'norma': {'acto': norma.get('acto'), 'estado': norma.get('estado'),
                                    'obligatoria': bool(norma.get('obligatoria'))},
            'etapas': etapas_de_la_norma(registro), 'pasos': pasos, 'anios': anios,
            'anio_presentacion': anio_presentacion, 'origen_anio': origen_anio if anio_presentacion else None,
            'huecos': huecos}


def ejemplo_metodologia_pide(registro: RegistroNormativo) -> dict[str, Any]:
    """072:RF-112: la respuesta a «¿Cómo se elabora el PIDE según la normativa?» para el corpus de conocimiento del
    asistente: las etapas del art. 6.2 y del art. 11.6, cada paso con su artículo y sus formatos, y el estado jurídico de
    la norma. Sale de la biblioteca; el corpus (``corpus_conocimiento``) la toma de aquí para no repetirla."""
    pasos = pasos_de_la_norma(registro)
    etapas = etapas_de_la_norma(registro)
    acto = pasos[0]['cita']['acto']
    estado = pasos[0]['cita']['estado']
    lineas = [f'Según {acto} (estado jurídico: {estado}; se usa como referencia, no obliga):',
              f'Estudio de planeamiento de largo plazo, etapas del {etapas["largo_plazo"]["cita"]["articulo"]}:']
    citas = [f'PIDE:{acto} {etapas["largo_plazo"]["cita"]["articulo"]}', f'PIDE:{acto} {etapas["pide"]["cita"]["articulo"]}']
    for etapa, rotulo in (('largo_plazo', None), ('pide', f'PIDE, etapas del {etapas["pide"]["cita"]["articulo"]}:')):
        if rotulo:
            lineas.append(rotulo)
        for p in (x for x in pasos if x['etapa'] == etapa):
            formatos = ', '.join(f['codigo'] for f in p['formatos'])
            lineas.append(f'{p["orden"]}. {p["titulo"]} ({p["articulo"]})' + (f': {formatos}' if formatos else '') + '.')
            citas.append(f'PIDE:{acto} {p["articulo"]}')
    return {'fuente': 'normas', 'norma': 'PIDE', 'tipo': 'metodologia', 'forma': 'norma',
            'grupo': 'metodologia:pide', 'documento': 'metodologia:pide',
            'entrada': '¿Cómo se elabora el PIDE según la normativa vigente? Cita la norma y el numeral de cada paso.',
            'salida': '\n'.join(lineas), 'citas': sorted(set(citas))}

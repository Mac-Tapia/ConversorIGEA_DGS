"""Spec 116 — lo que el regulador observó a los estudios de costos del VAD, leído de sus informes de absolución (116:RF-67)."""
from __future__ import annotations

from convertersmartgrid.adaptadores.vad import observaciones_historicas as vad


def _pag(*textos):
    return [{'pagina': n, 'texto': t} for n, t in enumerate(textos, 1)]


NUMERADO = _pag(
    'Estudio de Costos del VAD 2030-2034\nRED NORTE\nObservación 1: Contabilidad ............ 4',
    '2.1 Antecedentes\nObservación 1: Contabilidad\nEl A-Formato II no cuadra con los estados financieros.\nResultados\nDebe corregirlo.\n'
    'Análisis de la absolución:\nLa empresa lo explicó.\nResultado de la absolución:\nObservación absuelta.',
    'Observación 2: Trazabilidad\nLas hojas de cálculo llevan valores pegados.\nResultados:\nEntregar el modelo vinculado.\n'
    'Análisis de la absolución:\nSolo vincula una hoja.\nResultado de la absolución:\nObservación parcialmente absuelta.\n'
    'Se considera absuelto lo primero. No obstante, lo demás queda no absuelto.',
    # El apartado siguiente vuelve a contar desde 1.
    '2.2 Pérdidas\nObservación 1: Balance\nLas pérdidas técnicas no tienen sustento.\nAnálisis de la absolución:\nNo respondió.\n'
    'Resultado de la absolución:\nObservación no absuelta.')

SIN_NUMERO = _pag('INFORME DE ANÁLISIS DEL LEVANTAMIENTO\n2.0 RECOPILACIÓN', *[
    f'{t}\nRespuesta de Red Sur\nSe adjunta el anexo {k}{k}.\nAnálisis:\nSe revisó.\nResultado del análisis:\n{c}'
    for k, (t, c) in zip('abcde', (('La empresa no presentó el organigrama ni los salarios.', 'Se considera que la observación ha sido absuelta.'),
                 ('El metrado del alumbrado no coincide con el informe.', 'Se considera que la observación no ha sido absuelta.'),
                 ('Los SAIDI y SAIFI no tienen registro de interrupciones.', 'Se considera que la observación na ha sido absuelta.'),
                 ('La muestra de clientes es incompleta.', 'La observación ha sido parcialmente absuelta.'),
                 ('Las cuadrillas no tienen rendimiento.', 'La empresa no absuelve lo observado.')))])


def test_116_rf67_informe_numerado_por_apartados():
    """116:RF-67 — cada observación con su conclusión, aunque la cuenta vuelva a empezar; el índice no es una observación."""
    o = vad.extraer(NUMERADO, {'documento': 'a.pdf'})
    assert [(x['numero'], x['pagina'], x['conclusion']) for x in o] == [
        ('1', 2, 'subsanada'), ('2', 3, 'parcialmente subsanada'), ('1', 4, 'no subsanada')]
    assert 'Debe corregirlo' in o[0]['observacion'] and o[0]['analisis'] == 'La empresa lo explicó.' and o[0]['documento'] == 'a.pdf'
    assert 'Información contable y formatos' in o[0]['temas'] and 'Trazabilidad y vínculos de los cálculos' in o[1]['temas']
    assert vad.periodo_de(NUMERADO) == '2030-2034'


def test_116_rf67_informe_sin_numerar():
    """116:RF-67 — sin encabezados, una observación empieza donde acabó la conclusión anterior, y las marcas que se repiten en
    cada página no se toman por encabezados de página."""
    o = vad.extraer(SIN_NUMERO, {})
    assert [x['conclusion'] for x in o] == ['subsanada', 'no subsanada', 'no subsanada', 'parcialmente subsanada', 'no subsanada']
    assert [x['observacion'][:12] for x in o[1:]] == ['El metrado d', 'Los SAIDI y ', 'La muestra d', 'Las cuadrill']
    assert all(x['respuesta'].startswith('Se adjunta el anexo') for x in o)


def test_116_rf67_lo_que_no_es_una_absolucion_no_da_nada():
    """116:RF-67 — una carta o un oficio que nombra observaciones no es un informe de absolución."""
    assert vad.extraer(_pag('Observación 1: se pide el modelo.\nAtentamente,'), {}) == [] and vad.periodo_de(_pag('sin años')) == ''

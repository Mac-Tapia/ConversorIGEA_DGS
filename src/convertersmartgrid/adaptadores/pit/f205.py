"""F-205 «Selección de alternativa óptima» de la Norma Tarifas desde la comparación de alternativas (107:RF-72).

Lo que pide el art. 37 (Formato F-205): el costo total presente de cada alternativa, «al inicio del año 1, llevados a
valor presente con la Tasa de Actualización establecida en el Artículo 79º de la LCE», con la inversión por nivel
(transmisión MAT y AT, transformación MAT/AT y AT/MT), el OyM, las pérdidas y el costo total, con dos decimales y en
US$, y el nombre de la de menor costo total. Todo sale de ``alternativas.evaluar``: este módulo no calcula ningún
valor presente, solo lo lleva a las celdas.

Por qué no se convierte otra moneda: la plantilla dice «US$» y la comparación no trae tipo de cambio; un monto
convertido con un cambio supuesto sería un dato inventado. Esas celdas quedan vacías con su causa.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import NIVELES_F205
from .plantillas import MOTOR, cargar_mapeo, celdas_de_formato, comprobar as _comprobar, plantilla as _plantilla

__all__ = ['CODIGO', 'MONEDA', 'celdas_f205']

CODIGO = 'F-205'
#: La moneda de la plantilla (fila 9, columna J: «US$»).
MONEDA = 'USD'
#: Los niveles que reparte la comparación, en el orden de las columnas C a F de la plantilla.
_CAMPO_NIVEL = dict(zip(NIVELES_F205, ('inv_mat', 'inv_at', 'inv_mat_at', 'inv_at_mt')))


def _descripcion(nombre: str, alternativas: Any) -> str | None:
    """Resumen de la alternativa: la descripción de cada cambio, o su acción y su elemento."""
    alt = next((a for a in alternativas or () if isinstance(a, Mapping) and a.get('nombre') == nombre), None)
    if alt is None:
        return None
    partes = []
    for c in alt.get('cambios') or ():
        e = c.get('elemento')
        partes.append(str(c.get('descripcion') or f'{c.get("accion")} {e.get("id") if isinstance(e, Mapping) else e}'))
    return '; '.join(partes) or None


def _fila(alt: Mapping[str, Any], alternativas: Any) -> dict[str, Any]:
    fila: dict[str, Any] = {'nombre': alt['nombre'], 'descripcion': _descripcion(alt['nombre'], alternativas),
                            '_motivos': {}}
    motivos = fila['_motivos']
    if fila['descripcion'] is None:
        motivos['descripcion'] = 'la alternativa no está en el JSON de alternativas entregado'
    montos = ('inversion', 'coym', 'perdidas', 'costo_total', *_CAMPO_NIVEL.values())
    desglose = (alt.get('valor_presente_desglose') or {}).get(MONEDA)
    if not alt.get('completa'):
        causa = 'alternativa incompleta, fuera de la comparación: ' + '; '.join(alt.get('motivos') or ())
    elif desglose is None:
        monedas = sorted(alt.get('valor_presente') or ())
        causa = (f'la comparación está en {monedas} y el F-205 pide US$ (art. 37): sin tipo de cambio declarado no se '
                 'convierte')
    else:
        causa = ''
    if causa:
        for campo in montos:
            fila[campo] = None
            motivos[campo] = causa
        return fila
    anio = desglose.get('anio_inicial')
    fila.update(inversion=round(desglose['inversion'], 2), coym=round(desglose['coym'], 2),
                perdidas=round(desglose['perdidas'], 2), costo_total=round(desglose['total'], 2))
    actualizado = f'valor presente al inicio del año {anio} (año 1) con la tasa del registro, por el año de cada flujo'
    motivos.update({'_calculo:inversion': (f'inversión de cada obra en su año, {actualizado}' if desglose.get('inversion_actualizada')
                                           else 'inversión del año 1, sin actualizar'),
                    '_calculo:coym': f'COyM de los años 2 en adelante, {actualizado}',
                    '_calculo:perdidas': f'diferencia de pérdidas con el año 1 sin instalación (art. 11.3), {actualizado}',
                    '_calculo:costo_total': 'inversión + COyM + pérdidas'})
    por_nivel = (alt.get('inversion_por_nivel') or {}).get(MONEDA)
    for nivel, campo in _CAMPO_NIVEL.items():
        if por_nivel is None:
            fila[campo] = None
            motivos[campo] = 'sin la regla pit.niveles_tension_kv (art. 12.1.1) no se reparte la inversión por nivel'
        else:
            fila[campo] = round(float(por_nivel.get(nivel) or 0.0), 2)
            motivos[f'_calculo:{campo}'] = f'inversión de los elementos de {nivel} (art. 12.1.1 y nota (3))'
    return fila


def celdas_f205(registro: RegistroNormativo, entrada: Mapping[str, Any], fecha: str | None = None) -> dict[str, Any]:
    """Las celdas del F-205 desde ``entrada``: ``fuente`` (nombre y huella del JSON de alternativas), ``comparacion``
    (``Comparacion.como_dict()``), ``area``, y, si se tienen, ``alternativas`` (el JSON, para la descripción) y
    ``sistema`` (el sistema eléctrico)."""
    comp = entrada['comparacion']
    alternativas = comp.get('alternativas') or ()
    filas = [_fila(a, entrada.get('alternativas')) for a in alternativas]
    cabecera = {'area': entrada.get('area'), 'sistema': entrada.get('sistema')}
    motivos_cab = {} if entrada.get('sistema') else {
        'sistema': 'la comparación es del área de demanda entera; el sistema eléctrico no se declaró'}
    datos = {'fuente': entrada['fuente'], 'cabecera': cabecera, '_motivos_cabecera': motivos_cab,
             'bloques': {'alternativas': filas}}
    mapeo = cargar_mapeo()
    resultado = celdas_de_formato(registro, CODIGO, datos, mapeo=mapeo, fecha=fecha)
    # La seleccionada va tras el bloque: se desplaza con las filas que el bloque inserte.
    sel = mapeo['formatos'][CODIGO]['seleccionada']
    plantilla, _ = _plantilla(registro, CODIGO, fecha)
    _comprobar(CODIGO, plantilla, *sel['rotulo'])
    letra = ''.join(ch for ch in sel['celda'] if ch.isalpha())
    fila_plantilla = int(''.join(ch for ch in sel['celda'] if ch.isdigit()))
    fila = fila_plantilla + int(resultado['filas_a_insertar'].get('alternativas', 0))
    orden = list(comp.get('orden') or ())
    traza = {'fuente': {'nombre': str(entrada['fuente']['nombre']), 'huella': str(entrada['fuente']['huella'])},
             'motor': MOTOR, 'regla': resultado['regla'], 'campo': sel['campo'],
             'calculo': 'la alternativa completa de menor costo total (art. 11.3)'}
    if not orden:
        traza['motivo'] = 'ninguna alternativa completa y en una sola moneda: no hay seleccionada'
    resultado['celdas'].append({'id': f'{CODIGO}!seleccionada', 'cuadro': CODIGO, 'bloque': 'seleccionada', 'fila': 0,
                                'campo': sel['campo'], 'columna': sel['rotulo'][2], 'celda': f'{CODIGO}!{letra}{fila}',
                                'valor': orden[0] if orden else None, 'traza': traza,
                                '_plantilla': (fila_plantilla, letra)})
    for a in alternativas:
        for h in a.get('huecos') or ():
            if h.get('regla') == 'pit.niveles_tension_kv':
                resultado['huecos'].append({'bloque': 'alternativas', 'causa': f'{a["nombre"]}: {h["elemento"]} sin '
                                                                              f'nivel: {h["causa"]}'})
    faltan = sorted({x for a in alternativas for x in a.get('anios_faltantes') or ()})
    if faltan:
        aviso = (f'el valor presente no cubre los años {faltan} del horizonte de 10 años de la nota (4): sin demanda '
                 'proyectada')
        resultado['avisos'] = [*resultado.get('avisos', []), aviso]
    return resultado

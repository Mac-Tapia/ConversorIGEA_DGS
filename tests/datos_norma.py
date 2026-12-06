"""Registro normativo y catálogo de módulos sintéticos para las pruebas de la metodología por entregable (spec 114,
RF-68 a RF-90). Ningún valor de una empresa ni de un periodo: actos «SINT-…» con valores de prueba."""
from __future__ import annotations

import json

from convertersmartgrid.aplicacion.costos_fuentes import Costo, FuenteCostos, TablaCostos
from convertersmartgrid.dominio.registro_normativo import cargar_registro

MONEDA = 'XTS'


def regla(clave, valor, articulo='art. 1'):
    return {'clave': clave, 'valor': valor, 'cita_literal': f'«{clave}»', 'pagina': '1', 'articulo_o_anexo': articulo}


def reglas_base(*, tolerancia=0.05, fu=1.0, tasa=0.11, horizonte=10, vida=25, coym=3.0):
    return [
        regla('pit.diagnostico.niveles_tension_rangos_kv',
              {'MAT': {'kv': [500, 220, 138]}, 'AT': {'desde_kv': 30, 'menor_que_kv': 138},
               'MT': {'mayor_que_kv': 1, 'menor_que_kv': 30}, 'BT': {'hasta_kv': 1}}),
        regla('calidad.tension.tolerancia_ntcse', {'general': tolerancia}),
        regla('calidad.tension.tolerancia_ntcser', {'MT': 0.06, 'BT': 0.075}),
        regla('pit.factor_utilizacion_max', fu),
        regla('pit.tasa_actualizacion', tasa),
        regla('pit.vida_util_anios', vida),
        regla('pit.horizonte_alternativas_anios', horizonte),
        regla('pit.coym_pct', coym),
        regla('pit.criterio_alternativas', 'minimo_costo_total_inversion_coym_perdidas'),
        regla('pit.costo_total', 'valor_presente(inversion+operacion+mantenimiento+perdidas)'),
        regla('pit.coym_metodo', 'porcentaje_de_la_inversion'),
        regla('pit.tasa_actualizacion_fuente', 'art. 79 de la LCE'),
        regla('pit.n1_demanda_min_mw', 0.0),
        regla('pit.reserva.costo_fuente', 'base_de_datos_modulos_estandar_vigente'),
    ]


def registro(tmp_path, reglas=None, nombre='reg'):
    datos = {'esquema': 'registro_normativo_v1', 'normas': [
        {'acto': 'SINT-NORMA', 'titulo': 'Norma sintética', 'estado_juridico': 'vigente_comprobada', 'sha256': 'd' * 64,
         'vigencia_desde': '2001-01-01', 'reglas': reglas if reglas is not None else reglas_base()}]}
    carpeta = tmp_path / nombre
    carpeta.mkdir(exist_ok=True)
    (carpeta / 'r.json').write_text(json.dumps(datos), encoding='utf-8')
    return cargar_registro(carpeta)


def tablas():
    fuente = FuenteCostos('Módulos sintéticos', 'transmision', 'SINT-001', 2001, MONEDA, 'https://ejemplo.invalid',
                          '2001-01-01', 'f' * 64)
    filas = {
        ('TP-SINT', '', '', ''): Costo('TP-SINT', '', '', '', 'Transformador sintético', {'total': 900.0}, fuente,
                                       unidad='u'),
        ('LT-SINT', '', '', ''): Costo('LT-SINT', '', '', '', 'Terna sintética', {'total': 50.0}, fuente, unidad='km'),
        ('BC-SINT', '', '', ''): Costo('BC-SINT', '', '', '', 'Compensación sintética', {'total': 120.0}, fuente,
                                       unidad='u'),
    }
    return {'transmision': TablaCostos(fuente, filas)}


DECLARACION = {
    'transformador': {'codigo': 'TP-SINT', 'unidad': 'u'},
    'terna': {'codigo': 'LT-SINT', 'unidad': 'km'},
    'compensacion': {'codigo': 'BC-SINT', 'unidad': 'u', 'q_mvar': 5.0},
    'banco': {'codigo': 'BC-SINT', 'unidad': 'u'},
}

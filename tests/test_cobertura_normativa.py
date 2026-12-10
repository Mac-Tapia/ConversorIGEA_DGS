"""Cobertura normativa del PIDE, el PIT, el VNR y el VAD, unidad por unidad (072:RF-120, 072:RF-121, 107:RF-66,
108:RF-80, 108:RF-81).

Por qué (usuario, 2026-12-08): «el PIDE debe cubrir todos sin excepción ninguna los artículos con sus numerales y
acápites», «igual el PIT debe cumplir» y «haz lo mismo para VNR y VAD». Cada unidad del registro tiene su fila en la
matriz, y lo que falta, su tarea abierta: esta prueba cae si una unidad queda sin fila, si la copia de la norma cambia
sin revisar la matriz, si una fila dice «cubierto» sin un RF probado, o si una tarea se cierra dejando su fila en falta.

La regeneración desde las copias oficiales pide ``CSG_FUENTES_NORMATIVAS`` (fuera de git).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from apoyo import cargar_herramienta

RAIZ = Path(__file__).resolve().parents[1]
CN = cargar_herramienta('cobertura_normativa.py')
RN = cargar_herramienta('registro_norma_completa.py')
ES = cargar_herramienta('estado_specs.py')


# ----------------------------------------------------------------- las matrices reales

@pytest.mark.parametrize('norma', [n for n in CN.NORMAS
                                   if (RAIZ / 'config' / 'cobertura_normativa' / f'{n}.json').is_file()])
def test_cada_unidad_de_la_norma_tiene_su_fila_y_cada_falta_su_tarea_abierta(norma):
    """072:RF-121, 107:RF-66, 108:RF-81 — la matriz es fiel al registro, a las specs y a las pruebas."""
    matriz, errores = CN.comprobar(norma)
    assert not errores, '\n'.join(errores[:40])
    assert sum(CN.resumen(matriz).values()) == len(matriz['unidades']) > 0


def test_las_cuatro_normas_tienen_su_matriz():
    """072:RF-121, 107:RF-66, 108:RF-81 — ninguna norma del estudio queda sin revisar."""
    faltan = [n for n in CN.NORMAS if not (RAIZ / 'config' / 'cobertura_normativa' / f'{n}.json').is_file()]
    assert not faltan, f'sin matriz de cobertura: {faltan}'


@pytest.mark.parametrize('norma, articulos, formatos', [('pide', 20, 15), ('vnr', 49, 4)])
def test_el_registro_trae_todos_los_articulos_y_formatos(norma, articulos, formatos):
    """072:RF-120, 108:RF-80 — el registro escrito tiene la norma entera."""
    datos = json.loads((RAIZ / 'config' / RN.NORMAS[norma]['salida']).read_text(encoding='utf-8'))
    tipos = [r['valor']['tipo'] for r in datos['reglas']]
    assert tipos.count('articulo') == articulos
    assert tipos.count('formato') == formatos
    assert all(r['cita_literal'] and r['lineas'] and r['pagina'] for r in datos['reglas'])


def test_el_registro_de_los_tdr_trae_sus_diez_secciones_y_nueve_anexos_sin_la_relacion_de_empresas():
    """108:RF-80 — secciones con la numeración del índice; el Anexo N° 1 solo con su título (P13)."""
    datos = json.loads((RAIZ / 'config' / RN.NORMAS['vad']['salida']).read_text(encoding='utf-8'))
    por_clave = {r['clave']: r for r in datos['reglas']}
    assert [f'vad.tdr.{i}' in por_clave for i in range(1, 11)] == [True] * 10
    assert 'vad.tdr.9.2' in por_clave and 'vad.tdr.4.1.1' in por_clave
    assert sum(r['valor']['tipo'] == 'anexo' for r in datos['reglas']) == 9
    assert por_clave['vad.tdr.anexo.1']['cita_literal'] == 'Anexo N° 1: Relación de Empresas de Distribución Eléctrica'


def test_108_rf13_la_cita_cambia_el_nombre_de_una_empresa_por_su_categoria():
    """108:RF-13, 108:RF-80 — los TdR enumeran las distribuidoras de cada grupo: la cita lleva «[empresa]» en su lugar
    y el resto del texto, literal."""
    ce = RN._comprobar_entrega()
    terminos = ce.Terminos()
    terminos.anadir('Compania Ejemplo Norte', 'empresa')
    terminos.anadir('Sistema Arenal', 'sistema')
    cita = 'Grupo 1: Compania Ejemplo Norte S.A.A. y COMPAÑIA EJEMPLO NORTE; el Sistema Arenal queda en el grupo 2.'
    assert RN.sin_nombres(cita, ce, terminos) == ('Grupo 1: [empresa] S.A.A. y [empresa]; el [sistema] queda en el '
                                                  'grupo 2.')


@pytest.mark.parametrize('norma', sorted(RN.NORMAS))
def test_108_rf13_el_registro_escrito_no_nombra_ninguna_empresa(norma):
    """108:RF-13 — ninguna cita del registro completo trae el nombre de una empresa, un sistema o una red."""
    ce = RN._comprobar_entrega()
    terminos = ce.cargar_terminos(ce.RAIZ, ce.leer_manifiesto())
    ruta = RAIZ / 'config' / RN.NORMAS[norma]['salida']
    hallados = ce.buscar_en_texto(ruta.name, ruta.read_text(encoding='utf-8'), terminos)
    assert not hallados, sorted({(h.linea, h.termino) for h in hallados})[:10]


@pytest.mark.parametrize('norma', sorted(RN.NORMAS))
def test_el_registro_se_regenera_igual_desde_la_copia_oficial(norma):
    """072:RF-120, 108:RF-80 — la copia registrada da exactamente el fichero escrito."""
    base = os.environ.get('CSG_FUENTES_NORMATIVAS')
    if not base:
        pytest.skip('CSG_FUENTES_NORMATIVAS no está: la copia oficial está fuera de git')
    cfg = RN.NORMAS[norma]
    copia = Path(base) / RN.norma_registrada(cfg['acto'])['fichero_local']
    assert copia.is_file(), f'falta la copia {copia}'
    escrito = json.loads((RAIZ / 'config' / cfg['salida']).read_text(encoding='utf-8'))
    assert RN.generar(norma, copia) == escrito


# ----------------------------------------------------------------- los rojos de la comprobación

class _Spec:
    def __init__(self, rf, tareas):
        self.rf, self.tareas = set(rf), tareas


def _caso(**cambios):
    filas = {
        'n.1': {'estado': 'cubierto', 'rf': ['900:RF-1'], 'codigo': ['tools/cobertura_normativa.py:problemas']},
        'n.2': {'estado': 'falta', 'falta': 'el cálculo', 'tarea': '900:T2'},
        'n.3': {'estado': 'informativo', 'motivo': 'deber de Osinergmin'},
    }
    filas.update(cambios.pop('filas', {}))
    matriz = {'sha256_texto': 'a' * 64, 'unidades': filas}
    specs = {'900': _Spec(['1', '2'], [ES.Tarea('T2', cambios.pop('cerrada', False), 'x')])}
    citas = cambios.pop('citas', {'900': {'1'}})
    registro = cambios.pop('registro', {'n.1', 'n.2', 'n.3'})
    return CN.problemas(matriz, registro, cambios.pop('huella', 'a' * 64), specs, citas, RAIZ)


def test_la_comprobacion_pasa_con_una_matriz_fiel():
    """072:RF-121 — el caso base no tiene problemas."""
    assert _caso() == []


@pytest.mark.parametrize('cambio, espera', [
    ({'registro': {'n.1', 'n.2', 'n.3', 'n.4'}}, 'n.4: está en el registro y no en la matriz'),
    ({'huella': 'b' * 64}, 'la copia de la norma cambió'),
    ({'citas': {}}, '«cubierto» sin un RF que cite alguna prueba'),
    ({'cerrada': True}, 'su tarea 900:T2 está cerrada'),
    ({'filas': {'n.2': {'estado': 'falta', 'falta': 'x', 'tarea': '900:T9'}}}, 'sin una tarea de su spec'),
    ({'filas': {'n.1': {'estado': 'cubierto', 'rf': ['900:RF-7'], 'codigo': ['x.py']}}}, 'no está definido'),
    ({'filas': {'n.3': {'estado': 'informativo'}}}, '«informativo» sin motivo'),
    ({'filas': {'n.1': {'estado': 'cubierto', 'rf': ['900:RF-1'], 'codigo': ['no/existe.py:f']}}}, 'no existe'),
])
def test_la_comprobacion_cae_con_cada_infidelidad(cambio, espera):
    """072:RF-121, 107:RF-66, 108:RF-81 — cada forma de mentir de la matriz la hace caer."""
    errores = _caso(**cambio)
    assert any(espera in e for e in errores), errores


# ----------------------------------------------------------------- el lector, con textos sintéticos

ARTICULADO = """Índice
CAPÍTULO PRIMERO ______ 1
Artículo 1.- Objeto ______ 1
Página 1 de 2
CAPÍTULO PRIMERO
DISPOSICIONES GENERALES
Artículo 1.- Objeto
Establecer los criterios.
Artículo 2.- Alcance
2.1 Se aplica a todas las empresas:
a) las de distribución;
b) las de transmisión.
2.2 Comprende lo siguiente:
1.- Media Tensión
a) Red aérea.
2.- Baja Tensión
a) Red aérea BT.
Página 2 de 2
Disposiciones Transitorias
Primera.- El primer año se entrega un día típico.
Anexos
ANEXO 1
PAUTAS
1. Pautas generales
1.1. Nada se duplica.
4 Fila de cuadro
2. Pautas geográficas
"""


def test_el_lector_de_articulos_da_cada_unidad_con_su_padre():
    """072:RF-120, 108:RF-80 — artículos, numerales, enumeraciones, literales, transitorias y anexos con numerales."""
    cfg = {**RN.NORMAS['vnr'], 'articulos': 2, 'transitorias': 1, 'anexos': ['1'], 'formatos': [], 'prefijo': 'x.'}
    us = RN._articulado(ARTICULADO.splitlines(), cfg)
    claves = [u.clave for u in us]
    assert claves == ['x.art_1', 'x.art_2', 'x.2.1', 'x.2.1.a', 'x.2.1.b', 'x.2.2', 'x.2.2.i01', 'x.2.2.i01.a',
                      'x.2.2.i02', 'x.2.2.i02.a', 'x.transitoria.1', 'x.anexo.1', 'x.anexo1.1', 'x.anexo1.1.1',
                      'x.anexo1.2']
    # 072:RF-111: la cita del artículo empieza en su rótulo, que está en sus líneas.
    assert us[0].texto() == 'Artículo 1.- Objeto Establecer los criterios.'
    assert 'Fila de cuadro' not in us[13].texto()
    RN.comprobar_completa(us, cfg, 'sintética')


def test_el_lector_falla_si_falta_un_articulo():
    """072:RF-120 — un artículo que no se lee impide regenerar."""
    cfg = {**RN.NORMAS['vnr'], 'articulos': 3, 'transitorias': 1, 'anexos': ['1'], 'formatos': [], 'prefijo': 'x.'}
    us = RN._articulado(ARTICULADO.splitlines(), cfg)
    with pytest.raises(RN.NormaError, match='artículos'):
        RN.comprobar_completa(us, cfg, 'sintética')


SECCIONES = """Contenido
1  Objetivo ________ 1
2  Alcance ________ 2
  Etapas del Estudio ________ 2
2.1.1  Etapa I: Información ________ 3
Anexos:
Anexo Nº 1: Relación de empresas
1 Objetivo
Establecer los términos.
2 Alcance
 Etapas del Estudio
Las etapas son:
2.1.1 Etapa I: Información
a) Antecedentes contables.
b) Organización.
1. Primera entrega.
2. Segunda entrega.
3 Empresa Uno
Anexo N° 1.- Relación de empresas
1 Empresa Uno
"""


def test_el_lector_de_secciones_numera_el_segundo_nivel_desde_el_indice():
    """108:RF-80 — la copia sin números de segundo nivel los recupera del índice; el Anexo N° 1, sin filas."""
    cfg = {**RN.NORMAS['vad'], 'secciones': 2, 'anexos': ['1'], 'prefijo': 'x.'}
    us = RN._secciones(SECCIONES.splitlines(), cfg)
    assert [u.clave for u in us] == ['x.1', 'x.2', 'x.2.1', 'x.2.1.1', 'x.2.1.1.a', 'x.2.1.1.b', 'x.2.1.1.i01',
                                     'x.2.1.1.i02', 'x.anexo.1']
    assert us[-1].texto() == 'Anexo N° 1: Relación de empresas'
    assert 'Empresa Uno' not in ' '.join(u.texto() for u in us)

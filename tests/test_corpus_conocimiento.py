"""Spec 072, RF-89 a RF-103: el corpus de conocimiento del asistente (normas, estudios elaborados y antecedentes)
para la H100; y 077:RF-78 (las normas en el índice ampliado).

Todo con datos sintéticos: una biblioteca de normas inventadas con las cuatro metodologías (PIDE, PIT, VAD y VNR) y tres
espacios de la web de una distribuidora ficticia con sus estudios en disco (PIT con módulos, PIDE en Word con su
CAPEX, obras de la escalera y VNR con el SICODI). El tokenizador es uno de palabras con la plantilla de chat: mide lo
mismo que el de la base sin bajarla.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores import estudios_elaborados as ee
from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.aplicacion.asistente import corpus_conocimiento as cc
from convertersmartgrid.dominio.registro_normativo import Norma, Regla, RegistroNormativo

RAIZ = Path(__file__).resolve().parents[1]
SAL = b'sal-de-prueba-072-conocimiento-00'
EMPRESA = 'Electro Ficticia Andina'
ALIMENTADORES = ('FICX101', 'FICX202', 'FICX303')
PROYECTO = 'PROYFICTICIO'


class TokFalso:
    """Un token por palabra, con la plantilla de chat de sistema, usuario y asistente."""

    eos_token = '<fin>'

    def apply_chat_template(self, mensajes, tokenize=False, add_generation_prompt=True):
        return ''.join(f"<{m['role']}> {m['content']} " for m in mensajes) + '<assistant>'

    def encode(self, texto, add_special_tokens=False):
        return str(texto).split()


FICHA_TOK = {'id': 'unsloth/Qwen3-4B-Instruct-2507-bnb-4bit', 'revision': 'f12db89cd5156e090618dded9b4367f23f8f3b33'}

# Frases distintas para que ninguna regla ni ficha sea casi duplicada de otra (Jaccard de 5-gramas < 0,85).
_TEMAS = {
    'PIDE': [('pide.horizonte_anios', 'art. 4.2', 5, 'años', 'El plan de inversiones abarca un horizonte de cinco años '
              'contados desde el año siguiente a la presentación del estudio.'),
             ('pide.tasa_crecimiento_minima', 'art. 7.1', 1.5, '%', 'La proyección de la demanda usa como mínimo la tasa '
              'de crecimiento vegetativo observada en los últimos diez años de registros de ventas.'),
             ('pide.diagnostico_caida_tension', 'Anexo 2, numeral 3', 5, '%', 'El diagnóstico de la red de media tensión '
              'identifica los tramos cuya caída supera el cinco por ciento respecto de la nominal.')],
    'PIT': [('pit.tasa_actualizacion', 'art. 15', 12, '%', 'Las alternativas de transmisión se comparan por su valor '
             'presente con la tasa de actualización fijada en la ley de concesiones eléctricas.'),
            ('pit.modulos_estandar', 'art. 22.3', 'base de módulos', '', 'La inversión de cada instalación se valoriza '
             'con los módulos estándar de inversión aprobados para el periodo tarifario vigente.'),
            ('pit.horizonte_planeamiento', 'art. 9', 10, 'años', 'El plan de transmisión cubre diez años y se revisa '
             'cada cuatro con la demanda observada en las subestaciones del área.')],
    'VAD': [('vad.factor_perdidas', 'art. 31', 0.08, '', 'Las pérdidas estándar reconocidas en distribución se '
             'determinan para la empresa modelo eficiente del sector típico correspondiente.'),
            ('vad.vida_util_redes', 'numeral 5.4', 30, 'años', 'La anualidad del valor nuevo de reemplazo se calcula '
             'con treinta años de vida útil para las redes aéreas de media tensión.'),
            ('vad.coym_porcentaje', 'Anexo 7', 3.2, '%', 'Los costos de operación y mantenimiento se expresan como '
             'porcentaje del valor nuevo de reemplazo de las instalaciones eficientes.')],
    'VNR': [('vnr.costos_sicodi', 'art. 3', 'SICODI', '', 'El valor nuevo de reemplazo se valoriza con los costos '
             'unitarios del sistema de información de costos de distribución publicado por el regulador.'),
            ('vnr.metrado_gis', 'art. 6.2', 'GIS', '', 'El metrado de las instalaciones proviene de la base gráfica '
             'georreferenciada entregada por la concesionaria con su fecha de corte.'),
            ('vnr.fecha_corte', 'Disposición complementaria 1', '31 de diciembre', '', 'La fecha de corte del inventario '
             'valorizado es el treinta y uno de diciembre del año anterior a la fijación.')],
}
_TITULOS = {
    'PIDE': ['Procedimiento para la elaboración del plan de inversiones en distribución eléctrica',
             'Modificatoria sobre la proyección de la demanda de los sistemas eléctricos rurales',
             'Criterios de diagnóstico de calidad de producto en redes de media tensión'],
    'PIT': ['Norma de tarifas y compensaciones de los sistemas secundarios de transmisión',
            'Base de datos de módulos estándar de inversión para subestaciones y líneas',
            'Lineamientos para el planeamiento de la transmisión en áreas de demanda'],
    'VAD': ['Términos de referencia del estudio de costos del valor agregado de distribución',
            'Resolución que fija los sectores típicos y la empresa modelo eficiente',
            'Manual de costos de operación, mantenimiento y gestión comercial'],
    'VNR': ['Procedimiento de valorización del valor nuevo de reemplazo de instalaciones',
            'Directiva de presentación de la información georreferenciada del inventario',
            'Guía del sistema de información de costos unitarios de distribución'],
}


def registro_sintetico(*, sin: str | None = None) -> RegistroNormativo:
    normas = {}
    for norma, temas in _TEMAS.items():
        if norma == sin:
            continue
        for k, (clave, art, valor, unidad, cita) in enumerate(temas):
            acto = f'RES-{norma}-{k + 1:03d}-2024'
            normas[acto] = Norma(acto=acto, titulo=_TITULOS[norma][k], estado_juridico='vigente_comprobada',
                                 vigencia_desde=f'202{k}-0{k + 1}-15', url=f'https://normas.invalid/{norma.lower()}/{k}',
                                 reglas=(Regla(clave=clave, valor=valor, unidad=unidad, articulo_o_anexo=art,
                                               cita_literal=cita, interpretacion=f'Se aplica al {norma} tal cual.'),))
    return RegistroNormativo(normas=normas)


# ------------------------------------------------------------------------------------- los espacios de la web, inventados
_PROSA = [
    {'diag': 'El diagnóstico halló tres tramos troncales con caída de tensión superior al límite en la hora punta de '
             'invierno, todos aguas abajo del seccionador de la plaza principal.',
     'proy': 'La proyección usa la tendencia de las ventas industriales, que crecen por la agroexportación del valle.',
     'alt': 'Se comparan dos refuerzos: el cambio de conductor del troncal y un banco de condensadores en la cola.'},
    {'diag': 'Las subestaciones de distribución rurales muestran sobrecarga estacional durante la cosecha, con '
             'transformadores al ciento diez por ciento de su potencia nominal.',
     'proy': 'La demanda residencial crece con las nuevas habilitaciones urbanas aprobadas por la municipalidad.',
     'alt': 'Las alternativas son repotenciar las subestaciones críticas o transferir carga al alimentador vecino.'},
    {'diag': 'No hay violaciones de tensión, pero la cargabilidad del cable de salida llega al noventa por ciento en '
             'la máxima demanda registrada por el medidor de cabecera.',
     'proy': 'El crecimiento comercial del centro histórico se modela con la tasa del padrón de suministros.',
     'alt': 'Se evalúa un segundo circuito de salida frente a la reconfiguración con la troncal paralela.'},
]


def _docx(ruta: Path, secciones: list[tuple[str, list[str]]], encabezado: str) -> None:
    import docx
    d = docx.Document()
    for titulo, parrafos in secciones:
        d.add_paragraph().add_run(titulo).bold = True
        d.add_paragraph(encabezado)
        for p in parrafos:
            d.add_paragraph(p)
        d.add_paragraph('Página 2 de 9')
    d.save(str(ruta))


def espacio_sintetico(raiz: Path, n: int, *, sin: tuple[str, ...] = ()) -> Path:
    alim = ALIMENTADORES[n]
    prosa = _PROSA[n]
    e = raiz / f'esp{n}'
    salida = e / 'salida'
    salida.mkdir(parents=True)
    capex = {'lector': 'calamine', 'hoja': f'CAPEX-{n}', 'fuente': {'sha256': f'{n}' * 64, 'bytes': 1000 + n,
                                                                   'ruta': f'D:/datos/{EMPRESA}/capex.xlsx'},
             'lectura_utc': f'2026-12-0{n + 1}T10:00:00Z', 'unidades': {'costo': 'US$'}}
    ws = {'id': f'esp{n}', 'pf_projects': {PROYECTO: {}}, 'groups': {alim: {}},
          'datos_empresa': {'razon_social': EMPRESA},
          'obras_aplicadas': [{'tipo': 'banco', 'alimentador': alim, 'costo': 1200.5 + n, 'moneda': 'US$',
                               'eleccion': {'procedencia_capex': capex}}]}
    (e / 'workspace.json').write_text(json.dumps(ws), encoding='utf-8')
    if 'pit' not in sin:
        c = e / 'expedientes_pit' / f'AD9{n}' / '2027-2036'
        c.mkdir(parents=True)
        memoria = {'diagnostico': {'metodologia': f'{prosa["diag"]} En {alim} de {EMPRESA} se midió con su registrador.',
                                   'criterios': {'caida_max': 5}, 'entradas': {'alimentador': alim},
                                   'resultados': {'tramos': n + 3}},
                   'proyeccion': {'metodologia': prosa['proy'], 'criterios': {'motor': 'tendencia'},
                                  'entradas': {'anios': [2027, 2036]}, 'resultados': {'mw_2036': 12.5 + n}}}
        (c / 'memoria.json').write_text(json.dumps(memoria, ensure_ascii=False), encoding='utf-8')
        resumen = {'area': f'AD9{n}', 'demanda': {'motor': 'tendencia', 'por_anio': [
            {'anio': 2027 + k, 'demanda_mw': 10 + n + k * 0.7} for k in range(3)]},
            'alternativa': {'nombre': f'Alternativa {n + 1}', 'posicion': 1, 'de': 2,
                            'inversion': {'US$': 100000 * (n + 1)}, 'valor_presente': {'US$': 80000 * (n + 1)}},
            'programa': {'filas': [{'anio': 2028 + n, 'accion': 'alta', 'elemento': f'Celda 60 kV de {alim}',
                                    'titular': EMPRESA}]}}
        (c / 'resumen_ejecutivo.json').write_text(json.dumps(resumen, ensure_ascii=False), encoding='utf-8')
    if 'modulos_pit' not in sin:
        c = e / 'expedientes_pit' / f'AD9{n}' / '2027-2036'
        c.mkdir(parents=True, exist_ok=True)
        alternativas = {'alternativas': [{'nombre': f'Alternativa {n + 1}', 'inversion_detalle': {
            'lineas': [{'codigo': f'LT-060-AL-{240 + n}', 'tipo_obra': 'línea', 'nombre': f'Enlace {alim}',
                        'cantidad': 4.2 + n, 'unidad': 'km', 'costo': 52000.0 + n, 'moneda': 'US$',
                        'fuente': 'módulos estándar'}],
            'celdas': [{'codigo': f'CE-060-L{n}', 'cantidad': 1, 'costo': 30000 + n, 'moneda': 'US$',
                        'zona': ['costa', 'sierra', 'selva'][n]}]}}]}
        (c / 'alternativas.json').write_text(json.dumps(alternativas, ensure_ascii=False), encoding='utf-8')
    if 'pide' not in sin:
        meta = {'modulo': 'pide', 'entregable': 'PIDE', 'estudio': f'PIDE de {alim}', 'alimentador': alim}
        if 'capex' not in sin:
            meta['procedencia_capex'] = capex
        (salida / f'pide_{alim}.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
        _docx(salida / f'pide_{alim}.docx', [
            ('Diagnóstico de la red', [prosa['diag'], f'El alimentador {alim} sale de la SET principal.']),
            ('Proyección de la demanda', [prosa['proy'], f'Se proyecta {3.5 + n} MW al quinto año.']),
            ('Alternativas de solución', [prosa['alt'], f'La elegida cuesta US$ {150000 + n} sin IGV.'])],
            f'Estudio PIDE de {EMPRESA}')
    if 'capex' in sin:
        ws['obras_aplicadas'] = []
        (e / 'workspace.json').write_text(json.dumps(ws), encoding='utf-8')
    if 'obras' not in sin:
        escalera = {PROYECTO: {alim: [
            {'numero': 1, 'nombre': ['Banco de 300 kvar en la cola', 'Cambio de sección del troncal',
                                     'Segunda terna desde la barra'][n],
             'inversion': 5000 * (n + 1), 'costo_anual': 800 * (n + 1), 'elegida': True, 'plazo': 'corto plazo',
             'fraccion': 0.95, 'valle': True, 'u_min_mt': 0.951 + n / 100}]}}
        (salida / 'alternativas_escalera.json').write_text(json.dumps(escalera, ensure_ascii=False), encoding='utf-8')
    if 'sicodi' not in sin:
        (salida / 'vnr').mkdir()
        vnr = {'sicodi': f'202{4 + n}', 'huella_sicodi': f'h{n}' * 8, 'sector': f'SER-{n}', 'sector_sicodi': str(n + 2),
               'moneda': 'S/', 'formula': 'VNR = suma de metrado por costo unitario',
               'vnr_ie': 1234567.8 * (n + 1), 'vnr_ine': 23456.7 + n, 'vnr_total': 1258024.5 * (n + 1),
               'completo': n != 1, 'libro': f'D:/datos/{EMPRESA}/vnr.xlsx',
               'anualidad_vnr_real': {'anualidad': 150000.0 + n, 'factor': 0.1175, 'vida_util_anios': 30}}
        (salida / 'vnr' / 'resultado_vnr.json').write_text(json.dumps(vnr, ensure_ascii=False), encoding='utf-8')
    return e


@pytest.fixture
def espacios(tmp_path):
    raiz = tmp_path / 'web'
    for n in range(3):
        espacio_sintetico(raiz, n)
    return raiz


def _construir(destino, espacios_raiz, **kw):
    return cc.construir_corpus(destino, registro=kw.pop('registro', None) or registro_sintetico(),
                               estudios=ee.estudios_de(espacios_raiz), sal=SAL, tokenizador=TokFalso(),
                               ficha_tokenizador=FICHA_TOK, fecha='2026-12-06', **kw)


def _texto_de(carpeta: Path) -> str:
    return '\n'.join(p.read_text(encoding='utf-8', errors='replace') for p in carpeta.rglob('*')
                     if p.is_file() and p.suffix in ('.jsonl', '.json', '.md', '.csv'))


# ----------------------------------------------------------------------------------- RF-89, RF-90: la biblioteca entera
def test_072_rf89_cada_regla_es_un_ejemplo_con_su_norma_numeral_cita_entera_y_vigencia():
    """072:RF-89 — una pregunta por regla, que responde con el acto, el numeral, el valor, la vigencia y la cita
    literal entera, sin recortar."""
    larga = 'Texto literal de la norma. ' * 120
    reg = registro_sintetico()
    acto = 'RES-PIT-001-2024'
    n = reg.normas[acto]
    reg.normas[acto] = Norma(**{**n.__dict__, 'reglas': (Regla(**{**n.reglas[0].__dict__, 'cita_literal': larga}),)})
    ejemplos, examen = cc.ejemplos_normativos(reg, '2026-12-06')
    reglas = [e for e in ejemplos if e['tipo'] == 'regla']
    assert len(reglas) == len(examen) == sum(len(x.reglas) for x in reg.normas.values()) == 12
    e = next(x for x in reglas if x['documento'] == acto)
    assert e['norma'] == 'PIT' and acto in e['salida'] and 'art. 15' in e['salida'] and '12' in e['salida']
    assert larga.strip() in e['salida'], 'la cita literal va entera'
    assert '2020-01-15' in e['salida'], 'con su vigencia'
    assert e['citas'] == [f'PIT:{acto} art. 15']


def test_072_rf89_norma_de_cada_clave():
    """072:RF-89 — la norma de cada regla sale de su clave: PIDE, PIT, VAD y VNR, y los vínculos con el suyo."""
    assert cc.norma_de_clave('pide.horizonte_anios') == 'PIDE'
    assert cc.norma_de_clave('pit.tasa_actualizacion') == 'PIT'
    assert cc.norma_de_clave('vad.factor_perdidas') == 'VAD'
    assert cc.norma_de_clave('vnr.metrado_gis') == 'VNR'
    assert cc.norma_de_clave('vinculo.vnr_sicodi') == 'VNR'


def test_072_rf90_cada_entregable_con_su_metodologia_y_cada_norma_con_su_ficha():
    """072:RF-90 — la metodología de PIDE, PIT, VAD y VNR paso a paso, y una ficha por norma con todos sus
    numerales."""
    ejemplos, _ = cc.ejemplos_normativos(registro_sintetico(), '2026-12-06')
    met = {e['norma']: e for e in ejemplos if e['tipo'] == 'metodologia'}
    assert set(met) == set(cc.NORMAS)
    assert all(e['salida'].startswith('1.') for e in met.values())
    fichas = [e for e in ejemplos if e['tipo'] == 'norma']
    assert len(fichas) == 12 and all('Numerales que usa el conversor' in e['salida'] for e in fichas)


def test_072_rf90_la_biblioteca_real_tiene_las_cuatro_normas():
    """072:RF-89, RF-90 — la biblioteca del repositorio da reglas de PIDE, PIT, VAD y VNR (ninguna falta)."""
    from convertersmartgrid.aplicacion.biblioteca_normativa import cargar_biblioteca
    ejemplos, examen = cc.ejemplos_normativos(cargar_biblioteca(raiz=RAIZ), '2026-12-06')
    por = {n: sum(1 for e in ejemplos if e['tipo'] == 'regla' and e['norma'] == n) for n in cc.NORMAS}
    assert all(por[n] > 0 for n in cc.NORMAS), por
    assert len(examen) == sum(1 for e in ejemplos if e['tipo'] == 'regla')


# ------------------------------------------------------------------------------------------- RF-91: los estudios en disco
def test_072_rf91_los_estudios_de_los_espacios_como_pares_datos_seccion(espacios):
    """072:RF-91 — cada espacio da su PIT (memoria y resumen), sus módulos del PIT, su PIDE en Word por secciones, su
    CAPEX con su procedencia, sus obras de la escalera y su VNR con el SICODI; sin rutas en los datos."""
    registros = ee.estudios_de(espacios)
    cuenta = ee.recuento(registros)
    assert all(cuenta[f] >= 3 for f in ee.FUENTES_ESTUDIO), cuenta
    assert cuenta['modulos_pit'] == 6, 'dos módulos estándar por alternativa'
    pide = [r for r in registros if r['fuente'] == 'pide']
    assert {r['seccion'] for r in pide} >= {'Diagnóstico de la red', 'Proyección de la demanda',
                                            'Alternativas de solución'}
    capex = [r for r in registros if r['fuente'] == 'capex']
    assert any('calamine' in r['texto'] and '1111' in r['texto'] for r in capex), 'con su lector y su huella'
    for r in registros:
        assert 'D:/datos' not in json.dumps(r['datos'], ensure_ascii=False), 'sin rutas del equipo'
    assert ee.estudios_del_espacio(espacios / 'no_existe') == []


# ----------------------------------------------------------------------------------------------- RF-92: los seudónimos
def test_072_rf92_seudonimos_estables_y_ningun_nombre_en_lo_que_sale(tmp_path, espacios):
    """072:RF-92 — el mismo nombre da el mismo seudónimo con la misma sal; ni la empresa, ni el proyecto, ni los
    alimentadores, ni el área quedan en nada de lo que sale, y el manifiesto cuenta cero a la vista."""
    assert cc.seudonimo('FICX101', 'alimentador', SAL) == cc.seudonimo('ficx101', 'alimentador', SAL)
    assert cc.seudonimo('FICX101', 'alimentador', SAL) != cc.seudonimo('FICX101', 'alimentador', b'otra')
    m = _construir(tmp_path / 'corpus', espacios)
    texto = _texto_de(tmp_path / 'corpus' / 'colab')
    for nombre in (EMPRESA, PROYECTO, *ALIMENTADORES, 'AD90', 'Andina'):
        assert nombre not in texto, nombre
    assert '‹alimentador-' in texto and m['seudonimos']['nombres_a_la_vista'] == 0


def test_072_rf92_un_nombre_corto_se_busca_como_palabra_entera():
    """072:RF-92 — «Ica» no está en «técnica»: la comprobación propia va por palabra entera."""
    patrones = cc._patrones({'zonal': ['Ica']}, SAL)
    assert cc.nombres_a_la_vista('la evaluación técnica del sistema', patrones) == []
    assert cc.nombres_a_la_vista('el sistema Ica tiene tres SET', patrones) == ['Ica']



def test_072_rf92_los_codigos_que_contienen_un_nombre_llevan_su_seudonimo():
    """072:RF-92 — un nombre pegado a otro código también sale con seudónimo: «FICQ20» dentro de «FICQ201» (otro
    alimentador que el catálogo no trae), de «Obra_seccion_FICQ20», con cifras detrás («BAGUAF010», «Baguaf1») o con un
    guion de nodo («SQZ-S07»). En la corrida real del 2026-12-06 quedaron 84 así («TAS011», «BAGUA010», «Quanda1»).
    Una palabra común que contiene el nombre («proyectos», «baguafas») no se toca, y el seudónimo no es una fuga:
    «Proyecto» está dentro de «‹proyecto-…›»."""
    from convertersmartgrid.aplicacion.asistente.calidad_dataset_rag import nombres_visibles
    nombres = {'alimentador': ['FICQ20', 'QZ-S07'], 'sede': ['Baguaf'], 'proyecto': ['Proyecto']}
    texto = ('Obra_seccion_FICQ20 y FICQ201 desde el nodo SQZ-S07; BAGUAF010, Baguaf1(2) y BaguafN. '
             'Los proyectos del Proyecto en las baguafas.')
    reales = [n for v in nombres.values() for n in v]
    assert set(nombres_visibles(texto, reales)) == set(reales)
    hecho = cc.seudonimizar(texto, cc._patrones(nombres, SAL), SAL)
    for codigo in ('FICQ20', 'FICQ201', 'QZ-S07', 'BAGUAF010', 'Baguaf1', 'BaguafN'):
        assert codigo.casefold() not in hecho.casefold(), codigo
    assert 'Obra_seccion_‹alimentador-' in hecho and 'Los proyectos del ‹proyecto-' in hecho and 'baguafas' in hecho
    assert cc.seudonimo('FICQ201', 'alimentador', SAL) in hecho
    assert nombres_visibles(hecho, reales) == []


def test_072_rf92_el_seudonimo_va_despues_de_limpiar(tmp_path, espacios):
    """072:RF-92, RF-94 — la limpieza une la palabra partida al final de línea («FICQ-↵20» → «FICQ20»): el seudónimo va
    después, o el nombre reaparece en lo que sale (la corrida real del 2026-12-06 dejó así «TAS02»)."""
    extra = {'fuente': 'obras', 'espacio': 'esp0', 'documento': 'extra.json', 'seccion': 'obras de la troncal',
             'datos': {'alimentador': 'FICQ20'}, 'nombres': {'alimentador': ['FICQ20']}, 'forma': 'ficha',
             'texto': 'Se cambia el conductor de la troncal FICQ-\n20 entre sus dos seccionadores de cabecera, '
                      'con la obra Obra_seccion_FICQ20 y su enlace al alimentador FICQ201 vecino.'}
    cc.construir_corpus(tmp_path / 'corpus', registro=registro_sintetico(), estudios=[*ee.estudios_de(espacios), extra],
                        sal=SAL, tokenizador=TokFalso(), ficha_tokenizador=FICHA_TOK, fecha='2026-12-06')
    texto = _texto_de(tmp_path / 'corpus' / 'colab')
    assert 'FICQ' not in texto.upper() and 'troncal ‹alimentador-' in texto


# ------------------------------------------------------------------------------------- RF-93: las siete fuentes, o nada
@pytest.mark.parametrize('falta', ['pit', 'pide', 'capex', 'obras', 'sicodi', 'modulos_pit'])
def test_072_rf93_sin_una_fuente_no_sale_y_dice_cual(tmp_path, falta):
    """072:RF-93 — sin una de las siete fuentes no se escribe nada y el error dice cuál falta (un aviso no basta)."""
    raiz = tmp_path / 'web'
    for n in range(3):
        espacio_sintetico(raiz, n, sin=(falta,))
    with pytest.raises(cc.CorpusConocimientoError) as e:
        _construir(tmp_path / 'corpus', raiz)
    assert e.value.faltan == [falta] and falta in str(e.value)
    assert not (tmp_path / 'corpus').exists()


def test_072_rf93_sin_las_normas_de_un_entregable_no_sale(tmp_path, espacios):
    """072:RF-93 — si la biblioteca no trae ninguna regla del VNR, el corpus no sale y lo dice."""
    with pytest.raises(cc.CorpusConocimientoError) as e:
        _construir(tmp_path / 'corpus', espacios, registro=registro_sintetico(sin='VNR'))
    assert 'normas VNR' in e.value.faltan


# --------------------------------------------------------------------------------------- RF-94: la limpieza, regla a regla
def _ej(salida, entrada='¿Qué dice el estudio sobre la red?', **kw):
    return {'fuente': 'pide', 'norma': 'PIDE', 'tipo': 'pide', 'forma': 'ficha', 'grupo': kw.pop('grupo', 'g'),
            'documento': kw.pop('documento', 'd'), 'entrada': entrada, 'salida': salida, 'citas': [], **kw}


def test_072_rf94_nfc():
    _, c = cc.limpiar([_ej('La demanda crece en el valle de la costa sur.'.replace('é', 'e\u0301'))])
    assert c['nfc'] == 0
    limpios, c = cc.limpiar([_ej('La tensión cae en la cola del alimentador rural'.replace('ó', 'o\u0301'))])
    assert c['nfc'] == 1 and 'tensión' in limpios[0]['salida']


def test_072_rf94_mojibake():
    limpios, c = cc.limpiar([_ej('La proyecciÃ³n de la demanda usa la tendencia de ventas.')])
    assert c['mojibake'] == 1 and 'proyección' in limpios[0]['salida']


def test_072_rf94_corruptos_fuera():
    limpios, c = cc.limpiar([_ej('La caída de tensi\ufffdn supera el límite en la cola.')])
    assert c['corruptos'] == 1 and limpios == []


def test_072_rf94_ruido_de_ocr_y_palabras_partidas():
    limpios, c = cc.limpiar([_ej('La alternativa elegida refuer-\nza el troncal principal.\n~~ |||  ..  ##\nFin del texto.')])
    assert c['ruido_ocr'] == 1 and 'refuerza' in limpios[0]['salida'] and '|||' not in limpios[0]['salida']


def test_072_rf94_encabezados_y_pies_de_un_informe():
    secciones = [_ej(f'Estudio PIDE de la empresa\nPágina {k} de 9\nContenido propio número {k} de la sección '
                     f'con sus detalles técnicos.', forma='informe', documento='inf.docx', grupo=f'g{k}')
                 for k in range(4)]
    limpios, c = cc.limpiar(secciones)
    assert c['encabezados'] == 4
    assert all('Página' not in e['salida'] and 'Estudio PIDE de la empresa' not in e['salida'] for e in limpios)


def test_072_rf94_espacios():
    limpios, c = cc.limpiar([_ej('La  red\u00a0tiene   tres\r\n\n\n\ntramos con sobrecarga en punta.')])
    assert c['espacios'] == 1 and limpios[0]['salida'] == 'La red tiene tres\n\ntramos con sobrecarga en punta.'


def test_072_rf94_cifras_y_unidades():
    limpios, c = cc.limpiar([_ej('La barra de 22.9 kv lleva 3.5 MW y 450 KVA; cuesta S/.1200 o USD 300 al año.')])
    assert c['cifras_y_unidades'] == 1
    assert limpios[0]['salida'] == 'La barra de 22,9 kV lleva 3,5 MW y 450 kVA; cuesta S/ 1200 o US$ 300 al año.'


def test_072_rf94_vacios_o_cortos():
    limpios, c = cc.limpiar([_ej('Corto.'), _ej('Una respuesta con cuatro palabras al menos y su contexto.', entrada='')])
    assert c['vacios_o_cortos'] == 2 and limpios == []


def test_072_rf94_duplicados_exactos():
    limpios, c = cc.limpiar([_ej('La demanda del valle crece con la agroexportación.'),
                             _ej('La  demanda del valle crece con la agroexportación.')])
    assert c['duplicados_exactos'] == 1 and len(limpios) == 1


def test_072_rf94_casi_duplicados_con_su_umbral():
    """072:RF-94, RF-96 — dos casi iguales de la misma fuente y citas: uno; de dos normas distintas: los dos, en el
    mismo grupo."""
    base = 'La caída de tensión máxima admisible en media tensión es del cinco por ciento de la nominal en la red. '
    a, b = _ej(base * 3, grupo='a'), _ej(base * 3 + 'Fin.', grupo='b')
    unicos, c = cc.casi_duplicados_agrupados([a, b], 0.85)
    assert c['casi_duplicados'] == 1 and len(unicos) == 1
    a, b = _ej(base * 3, grupo='a', citas=['PIDE:R1 art. 1']), _ej(base * 3 + 'Fin.', grupo='b', citas=['PIDE:R2 art. 1'])
    unicos, c = cc.casi_duplicados_agrupados([a, b], 0.85)
    assert len(unicos) == 2 and c['grupos_unidos'] == 1 and unicos[0]['grupo_partido'] == unicos[1]['grupo_partido']


# --------------------------------------------------------------------------------------------- RF-95: tokenizado y tope
def test_072_rf95_lo_que_no_cabe_se_parte_en_partes_seguidas_sin_perder_nada():
    largo = '\n'.join(f'Párrafo {k} con su contenido propio y distinto de los demás párrafos del informe.'
                      for k in range(40))
    con, c = cc.tokenizar([_ej(largo)], TokFalso(), max_tokens=120)
    assert c['partidos'] == 1 and c['partes'] == len(con) > 1
    assert all(e['tokens'] <= 120 for e in con)
    assert all(f'(parte {i} de {len(con)})' in e['entrada'] for i, e in enumerate(con, 1))
    assert '\n'.join(e['salida'] for e in con) == largo


def test_072_rf95_una_pregunta_que_no_cabe_se_quita_y_se_cuenta():
    con, c = cc.tokenizar([_ej('Respuesta breve pero suficiente.', entrada='palabra ' * 500)], TokFalso(), max_tokens=120)
    assert con == [] and c['entrada_larga'] == 1


def test_072_rf95_el_tope_de_la_h100_y_el_perfil_de_entrenamiento():
    """072:RF-95 — 8.192 tokens por ejemplo, el mismo en el perfil con que entrena ``llm_destilacion``."""
    from convertersmartgrid.aplicacion.asistente.llm_destilacion import MAX_TOKENS_PERFIL
    assert cc.MAX_TOKENS == 8192 == MAX_TOKENS_PERFIL[cc.PERFIL_PROMPT]


def test_072_rf95_el_tokenizador_es_el_de_la_base_fijada():
    from convertersmartgrid.aplicacion.asistente.llm_destilacion import ficha_base
    base = ficha_base()
    assert (base['id'], base['revision']) == (FICHA_TOK['id'], FICHA_TOK['revision'])


# ---------------------------------------------------------------------------------------------- RF-96: las particiones
def test_072_rf96_reglas_siempre_entrenan_y_los_estratos_se_reparten_con_semilla():
    ejemplos = [{'fuente': 'normas', 'norma': 'PIT', 'tipo': 'regla', 'grupo': f'r{k}'} for k in range(5)]
    ejemplos += [{'fuente': 'pide', 'norma': 'PIDE', 'tipo': 'pide', 'grupo': f'p{k}'} for k in range(20)]
    ejemplos += [{'fuente': 'sicodi', 'norma': 'VNR', 'tipo': 'sicodi', 'grupo': 's0'}]
    p = cc.particionar(ejemplos, 7)
    assert set(range(5)) <= set(p['entrenamiento'])
    assert len([i for i in p['prueba'] if ejemplos[i]['fuente'] == 'pide']) == 2
    assert len([i for i in p['validacion'] if ejemplos[i]['fuente'] == 'pide']) == 2
    assert 25 in p['entrenamiento'], 'un estrato de menos de tres grupos entrena entero'
    assert p == cc.particionar(ejemplos, 7) and p != cc.particionar(ejemplos, 8)
    assert sorted(p['entrenamiento'] + p['validacion'] + p['prueba']) == list(range(len(ejemplos)))


def test_072_rf96_cada_seccion_de_un_informe_es_su_grupo_y_el_reparto_queda_en_80_10_10():
    """072:RF-96 — las secciones de un informe se reparten una a una: con el informe entero como un solo grupo, la
    corrida real del 2026-12-06 dejó 894 / 684 / 398 (dos informes del PIDE de cientos de secciones cayeron en validación y
    prueba). La fuga entre secciones de un mismo informe la sigue cerrando la puerta de casi duplicados (RF-99)."""
    temas = ('demanda', 'tensión', 'pérdidas', 'conductor', 'transformador', 'banco', 'regulador', 'subestación',
             'protección', 'costos')
    registros = [{'fuente': 'pide', 'espacio': 'antecedente', 'documento': f'informe_{d}.docx', 'forma': 'informe',
                  'seccion': f'{d}.{i}', 'datos': {'seccion': f'{d}.{i}'}, 'nombres': {}, 'uso': 'forma',
                  'texto': f'Sección {d}.{i} del informe sobre {temas[i % 10]} número {i * 7 + d} en su capítulo {d}.'}
                 for d in range(2) for i in range(50)]
    ejemplos = cc.ejemplos_de_estudios(registros, sal=SAL)
    partes = cc.particionar(ejemplos)
    n = len(ejemplos)
    assert len({e['grupo'] for e in ejemplos}) == n
    assert 0.75 * n <= len(partes['entrenamiento']) <= 0.85 * n, {k: len(v) for k, v in partes.items()}
    assert 0.05 * n <= len(partes['validacion']) <= 0.15 * n and 0.05 * n <= len(partes['prueba']) <= 0.15 * n


def test_072_rf96_un_grupo_nunca_se_parte_entre_particiones():
    ejemplos = [{'fuente': 'pide', 'norma': 'PIDE', 'tipo': 'pide', 'grupo': f'g{k // 3}'} for k in range(30)]
    p = cc.particionar(ejemplos)
    for parte in p.values():
        grupos = {ejemplos[i]['grupo'] for i in parte}
        assert not any(grupos & {ejemplos[i]['grupo'] for i in otra} for otra in p.values() if otra is not parte)


def test_072_rf96_sin_casi_duplicados_entre_particiones(tmp_path, espacios):
    """072:RF-96 — el informe de calidad no halla ningún casi duplicado entre particiones."""
    _construir(tmp_path / 'corpus', espacios)
    calidad = json.loads((tmp_path / 'corpus' / 'colab' / 'calidad' / 'calidad.json').read_text(encoding='utf-8'))
    assert calidad['pasa'] and not calidad['duplicados'].get('entre_particiones')


# ----------------------------------------------------------------------------------------------- RF-97: el examen
def test_072_rf97_el_examen_sin_fuga_y_con_su_umbral():
    examen = [{'grupo': 'regla:R#a', 'acto': 'RES-PIT-001-2024', 'numeral': 'art. 15', 'norma': 'PIT',
               'pregunta': '¿Qué norma y qué numeral fijan la tasa de actualización para el PIT, y con qué valor?'},
              {'grupo': 'regla:R#b', 'acto': 'RES-VAD-002-2024', 'numeral': 'numeral 5.4', 'norma': 'VAD',
               'pregunta': 'Copia exacta del ejemplo de entrenamiento sobre la vida útil de las redes aéreas.'}]
    ejemplos = [{'grupo': 'regla:R#a', 'entrada': 'Otra pregunta distinta', 'salida': 'otra respuesta distinta'},
                {'grupo': 'regla:R#b', 'entrada': 'Copia exacta del ejemplo de entrenamiento sobre la vida útil',
                 'salida': 'de las redes aéreas.'}]
    preguntas, fuera = cc.examen_sin_fuga(examen, ejemplos, [0, 1], 0.85)
    assert fuera == 1 and [q['grupo'] for q in preguntas] == ['regla:R#a']
    bien = 'Lo fija la RES-PIT-001-2024, en su art. 15: 12 %.'
    assert cc.acierta(examen[0], bien) == {'norma': True, 'numeral': True, 'cita': True}
    assert cc.acierta(examen[0], 'Lo fija la RES-PIT-001-2024, art. 16.')['cita'] is False
    r = cc.examinar_respuestas(examen, [bien, 'No lo sé.'])
    assert r['acierto_cita'] == 0.5 and r['aprobado'] is False and r['fallos'] == ['regla:R#b']
    assert cc.examinar_respuestas(examen[:1], [bien])['aprobado'] is True
    with pytest.raises(cc.CorpusConocimientoError):
        cc.examinar_respuestas(examen, [bien])


def test_072_rf97_el_examen_y_la_prueba_se_quedan_en_el_equipo(tmp_path, espacios):
    m = _construir(tmp_path / 'corpus', espacios)
    colab, local = tmp_path / 'corpus' / 'colab', tmp_path / 'corpus' / 'local'
    assert not any(p.name.startswith(('prueba', 'examen')) for p in colab.rglob('*'))
    examen = cc.leer_examen(tmp_path / 'corpus')
    assert len(examen) == m['examen']['preguntas'] > 0 and (local / 'prueba.jsonl').is_file()
    assert m['en_el_equipo'] == ['prueba', 'examen_metodologia']


# ------------------------------------------------------------------------------- RF-98: manifiesto, huella y no repetir
def test_072_rf98_el_manifiesto_cuenta_por_fuente_y_norma_con_su_huella(tmp_path, espacios):
    m = _construir(tmp_path / 'corpus', espacios)
    assert set(m['por_fuente']) == set(cc.FUENTES) and all(m['por_fuente'][f] > 0 for f in cc.FUENTES)
    assert all(m['normas_por_entregable'][n] > 0 for n in cc.NORMAS)
    assert set(m['limpieza']) >= {'nfc', 'mojibake', 'corruptos', 'ruido_ocr', 'encabezados', 'espacios',
                                  'cifras_y_unidades', 'vacios_o_cortos', 'duplicados_exactos', 'casi_duplicados'}
    assert m['limpieza']['encabezados'] > 0, 'los encabezados y las páginas del Word se quitan'
    assert m['tokenizador'] == FICHA_TOK and m['max_tokens'] == 8192 and m['regenerado'] is True
    assert m['por_particion']['validacion'] > 0 and m['por_particion']['entrenamiento'] > 0


def test_072_rf98_con_los_mismos_datos_no_se_reescribe_y_con_otros_si(tmp_path, espacios):
    """072:RF-98 — el mismo contenido no se regenera (el paquete con la misma huella no vuelve a salir);
    un estudio rehecho cambia la huella."""
    m1 = _construir(tmp_path / 'corpus', espacios)
    fichero = tmp_path / 'corpus' / 'colab' / 'entrenamiento.jsonl'
    antes = fichero.stat().st_mtime_ns
    m2 = _construir(tmp_path / 'corpus', espacios)
    assert m2['regenerado'] is False and m2['dataset_hash'] == m1['dataset_hash']
    assert fichero.stat().st_mtime_ns == antes
    otro = tmp_path / 'web2'
    shutil.copytree(espacios, otro)
    ruta = otro / 'esp0' / 'expedientes_pit' / 'AD90' / '2027-2036' / 'memoria.json'
    memoria = json.loads(ruta.read_text(encoding='utf-8'))
    memoria['diagnostico']['metodologia'] += ' Se añadió la medición del segundo semestre con el registrador nuevo.'
    ruta.write_text(json.dumps(memoria, ensure_ascii=False), encoding='utf-8')
    m3 = _construir(tmp_path / 'corpus', otro)
    assert m3['regenerado'] is True and m3['dataset_hash'] != m1['dataset_hash']


def test_072_rf98_el_lector_de_entrenamiento_comprueba_las_huellas(tmp_path, espacios):
    _construir(tmp_path / 'corpus', espacios)
    colab = tmp_path / 'corpus' / 'colab'
    registros, meta = cc.leer_particion(colab, 'entrenamiento')
    assert registros and all({'texto', 'respuesta'} <= set(r) for r in registros)
    assert meta['perfil_prompt'] == cc.PERFIL_PROMPT and meta['sistema'] == cc.SISTEMA
    assert cc.leer_particion(colab, 'seleccion')[0] == cc.leer_particion(colab, 'validacion')[0]
    with pytest.raises(cc.CorpusConocimientoError):
        cc.leer_particion(colab, 'prueba')
    with (colab / 'entrenamiento.jsonl').open('a', encoding='utf-8') as f:
        f.write('{"texto": "x", "respuesta": "y"}\n')
    with pytest.raises(cc.CorpusConocimientoError):
        cc.leer_particion(colab, 'entrenamiento')


# ---------------------------------------------------------------------------------- RF-99: el informe de calidad, puerta
def test_072_rf99_el_informe_de_calidad_va_en_el_paquete(tmp_path, espacios):
    m = _construir(tmp_path / 'corpus', espacios)
    calidad = tmp_path / 'corpus' / 'colab' / 'calidad'
    for f in m['calidad']['ficheros']:
        assert (calidad / f).is_file(), f
    assert cc.auditar_para_colab(tmp_path / 'corpus' / 'colab')['ok'] is True


def test_072_rf99_si_el_informe_no_pasa_no_se_publica_nada(tmp_path, espacios):
    def informe_rojo(ejemplos, particiones, destino, **kw):
        destino.mkdir(parents=True, exist_ok=True)
        return {'pasa': False, 'motivos': ['fuga: 3 casi duplicados entre particiones'], 'ficheros': []}
    with pytest.raises(cc.CorpusConocimientoError) as e:
        _construir(tmp_path / 'corpus', espacios, informe=informe_rojo)
    assert 'fuga' in str(e.value) and not (tmp_path / 'corpus').exists()


def test_072_rf99_la_auditoria_rechaza_un_paquete_sin_calidad(tmp_path, espacios):
    _construir(tmp_path / 'corpus', espacios)
    colab = tmp_path / 'corpus' / 'colab'
    (colab / 'calidad' / 'calidad.json').unlink()
    with pytest.raises(cc.CorpusConocimientoError) as e:
        cc.auditar_para_colab(colab)
    assert 'calidad' in str(e.value)


# ------------------------------------------------------------------------------------------ RF-100: el índice del asistente
def test_072_rf100_el_indice_ampliado_lleva_los_estudios_y_el_de_la_047_no(tmp_path, espacios, monkeypatch):
    from convertersmartgrid.aplicacion.asistente import indice
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    info = cc.guardar_instantanea(ee.estudios_de(espacios))
    assert info['estudios'] > 0
    trozos = cc.trozos_de_estudios()
    assert trozos and all(f.startswith('estudio:esp') for f, _ in trozos)
    assert any(EMPRESA in t for _, t in trozos), 'en local, con sus nombres reales'
    frags = indice._con_estudios([], indice.CORPUS_AMPLIADO)
    assert [f.fuente for f in frags] == [f for f, _ in trozos]
    assert indice._con_estudios([], indice.CORPUS_047) == []
    hallado = {'fuente': frags[0].fuente, 'texto': frags[0].texto}
    assert indice.verificables(RAIZ, [hallado], indice.CORPUS_AMPLIADO) == [hallado]
    antes = indice.huella(RAIZ, indice.CORPUS_AMPLIADO)
    assert indice.huella(RAIZ, indice.CORPUS_047) == indice.huella(RAIZ, indice.CORPUS_047)
    cc.guardar_instantanea(ee.estudios_de(espacios)[:2])
    assert indice.huella(RAIZ, indice.CORPUS_AMPLIADO) != antes, 'un estudio nuevo reindexa'


# ------------------------------------------------------------------------------------ RF-101: la familia de Colab y la H100
def test_072_rf101_la_familia_de_colab_con_su_grupo_sus_epocas_y_su_puerta():
    f = er.FAMILIAS['asistente_conocimiento']
    assert f['anonimizacion'] == 'en_origen' and f['puerta'] == 'tools/corpus_conocimiento.py examinar'
    assert er.GRUPOS['asistente_conocimiento'] == 'lenguaje'
    assert er.EPOCAS_MAXIMAS['asistente_conocimiento'] == 3 and er.EPOCAS_MAXIMAS['asistente_redaccion'] == 2
    # 113:RF-157: desde el 09-12 su puerta corre sola en la etapa vinculada, con el mismo examen.
    from convertersmartgrid.aplicacion.aprendizaje_continuo import SIN_PUERTA_AUTOMATICA
    from convertersmartgrid.aplicacion.asistente import puerta_lenguaje
    assert 'asistente_conocimiento' not in SIN_PUERTA_AUTOMATICA
    assert 'asistente_conocimiento' in puerta_lenguaje.FAMILIAS


def test_072_rf101_el_paquete_sale_solo_con_el_corpus_auditado(tmp_path, espacios):
    """072:RF-93, RF-101 — ``preparar_paquete`` audita el corpus: el bueno sale; sin el informe de calidad, no."""
    _construir(tmp_path / 'corpus', espacios)
    colab = tmp_path / 'corpus' / 'colab'
    rev, repo = 'a' * 40, 'dueno/proyecto'
    m = er.preparar_paquete(colab, familia='asistente_conocimiento', revision=rev, repositorio=repo,
                            destino=tmp_path / 'drive')
    assert m['familia'] == 'asistente_conocimiento'
    assert not any(f['ruta'].startswith(('prueba', 'examen')) for f in m['ficheros'])
    m2 = er.preparar_paquete(colab, familia='asistente_conocimiento', revision=rev, repositorio=repo,
                             destino=tmp_path / 'drive')
    assert m2['huella'] == m['huella'], 'el mismo corpus es el mismo paquete'
    (colab / 'calidad' / 'calidad.json').unlink()
    with pytest.raises(er.PaqueteProhibido) as e:
        er.preparar_paquete(colab, familia='asistente_conocimiento', revision=rev, repositorio=repo,
                            destino=tmp_path / 'drive2')
    assert 'calidad' in str(e.value)


def test_072_rf101_el_qlora_entrena_el_corpus_de_conocimiento_hasta_tres_epocas(tmp_path, espacios, monkeypatch):
    """072:RF-101 — ``asistente_qlora.py`` lee el corpus con su lector y su perfil de 8.192 tokens y admite tres
    épocas; una cuarta, no (sin GPU: se comprueba antes de entrenar)."""
    sys.path.insert(0, str(RAIZ / 'tools'))
    import asistente_qlora
    from convertersmartgrid.aplicacion.asistente import llm_destilacion
    _construir(tmp_path / 'corpus', espacios)
    colab = tmp_path / 'corpus' / 'colab'
    registros, meta, sistema = llm_destilacion.ejemplos_de_entrenamiento(
        colab, lectores={cc.TIPO_CORPUS: cc.leer_particion})
    assert registros and sistema == cc.SISTEMA and meta['perfil_prompt'] == cc.PERFIL_PROMPT
    llamadas = []
    monkeypatch.setattr(llm_destilacion, 'entrenar_epoca', lambda *a, **k: llamadas.append(k) or
                        {'checkpoint': str(tmp_path / f'ck{len(llamadas)}')})
    monkeypatch.setattr(llm_destilacion, 'ficha_base', lambda: dict(FICHA_TOK))
    assert asistente_qlora.main(['entrenar', '--dataset', str(colab), '--salida', str(tmp_path / 's3'),
                                 '--epocas', '3']) == 0
    assert len(llamadas) == 3 and cc.TIPO_CORPUS in llamadas[0]['lectores']
    assert asistente_qlora.main(['entrenar', '--dataset', str(colab), '--salida', str(tmp_path / 's4'),
                                 '--epocas', '4']) == 2


def _sin_antecedentes(tmp_path, monkeypatch):
    """Un equipo sin antecedentes: ni variable, ni perfil que los diga, ni carpeta de datos con ellos."""
    monkeypatch.delenv('CSG_ANTECEDENTES', raising=False)
    monkeypatch.setenv('CSG_DATOS', str(tmp_path / 'datos_sin'))
    perfil = tmp_path / 'perfil_sin.json'
    perfil.write_text('{}', encoding='utf-8')
    monkeypatch.setenv('CSG_PERFIL_EMPRESA', str(perfil))


def test_072_rf195_los_antecedentes_se_encuentran_sin_variable(tmp_path, monkeypatch):
    """072:RF-195 — variable, perfil de empresa y carpeta de datos, en ese orden; la herramienta usa la misma regla."""
    import argparse

    import corpus_conocimiento as herramienta

    from convertersmartgrid.aplicacion.antecedentes import ruta_configuracion
    _sin_antecedentes(tmp_path, monkeypatch)
    assert ruta_configuracion() is None
    estudios, avisos = herramienta._antecedentes(argparse.Namespace())
    assert estudios == [] and 'sin configuración de antecedentes' in avisos[0]
    comun = tmp_path / 'datos_sin' / 'datasets' / 'antecedentes.json'
    comun.parent.mkdir(parents=True)
    comun.write_text('{"antecedentes": []}', encoding='utf-8')
    assert Path(ruta_configuracion()) == comun
    assert herramienta._antecedentes(argparse.Namespace()) == ([], [])
    (tmp_path / 'perfil_sin.json').write_text(json.dumps({'antecedentes': 'del_perfil.json'}), encoding='utf-8')
    assert ruta_configuracion() == 'del_perfil.json'
    monkeypatch.setenv('CSG_ANTECEDENTES', 'de_la_variable.json')
    assert ruta_configuracion() == 'de_la_variable.json'


def test_072_rf101_la_web_ofrece_la_familia_y_dice_que_falta(tmp_path, espacios, monkeypatch):
    """072:RF-93, RF-101 — la fila de la web dice qué fuentes faltan sin leer los informes; con todas, está lista."""
    from convertersmartgrid.presentacion.web import entrenar_colab
    assert entrenar_colab.TITULOS['asistente_conocimiento']
    sale, no_sale = entrenar_colab.SALE['asistente_conocimiento']
    assert 'seudónimos' in sale and 'examen' in no_sale
    _sin_antecedentes(tmp_path, monkeypatch)
    monkeypatch.setenv('CSG_WEB_DATA', str(espacios))
    fila = entrenar_colab._fila(None, 'asistente_conocimiento', None)
    assert fila['listo'] is True and fila['falta'] is None
    vacia = tmp_path / 'vacia'
    espacio_sintetico(vacia, 0, sin=('sicodi', 'obras'))
    monkeypatch.setenv('CSG_WEB_DATA', str(vacia))
    fila = entrenar_colab._fila(None, 'asistente_conocimiento', None)
    assert fila['listo'] is False and 'sicodi' in fila['falta'] and 'obras' in fila['falta']
    assert ee.fuentes_presentes(vacia) == {'capex', 'pit', 'pide', 'modulos_pit'}


def test_072_rf101_la_herramienta_responde_a_help_y_examina(tmp_path, espacios):
    r = subprocess.run([sys.executable, str(RAIZ / 'tools' / 'corpus_conocimiento.py'), '--help'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    assert r.returncode == 0 and 'construir' in r.stdout and 'examinar' in r.stdout
    _construir(tmp_path / 'corpus', espacios)
    examen = cc.leer_examen(tmp_path / 'corpus')
    respuestas = tmp_path / 'r.json'
    respuestas.write_text(json.dumps([f"{q['acto']}, {q['numeral']}" for q in examen]), encoding='utf-8')
    sys.path.insert(0, str(RAIZ / 'tools'))
    import corpus_conocimiento as herramienta
    assert herramienta.main(['examinar', '--dataset', str(tmp_path / 'corpus'), '--respuestas', str(respuestas),
                             '--salida', str(tmp_path / 'examen.json')]) == 0
    assert json.loads((tmp_path / 'examen.json').read_text(encoding='utf-8'))['aprobado'] is True


# ---------------------------------------------------------------------- RF-102: los antecedentes de la 116, como forma
EMPRESA_B = 'Electro Vecina del Norte'
SEDE_B = 'VILLAREMOTA'


def _libro(ruta: Path, hojas: dict[str, list[list]]) -> Path:
    import openpyxl
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        h = libro.create_sheet(nombre)
        for f in filas:
            h.append(f)
    libro.save(ruta)
    return ruta


def _informe_b(ruta: Path) -> Path:
    """Un informe de PIDE de otra empresa con estilos de título, índice y figuras, como los Word reales."""
    import docx
    from docx.enum.style import WD_STYLE_TYPE
    d = docx.Document()
    for estilo in ('toc 1', 'table of figures'):
        d.styles.add_style(estilo, WD_STYLE_TYPE.PARAGRAPH)
    d.add_paragraph('Diagnóstico de la sede ........ 3', style='toc 1')
    d.add_paragraph('Figura 1. Diagrama unifilar ........ 9', style='table of figures')
    d.add_heading('Diagnóstico de la sede', level=1)
    d.add_paragraph(f'La sede {SEDE_B} presenta caídas de tensión superiores al cinco por ciento en el alimentador '
                    'QX-01, alimentado desde la SET Colina Alta, durante la máxima demanda de invierno.')
    d.add_heading('Propuesta de obras', level=1)
    d.add_paragraph('Se propone remodelar el troncal del QX-01 y transferir parte de su carga al alimentador QX-02 '
                    'mediante un seccionador de enlace en el punto de maniobra existente.')
    d.save(str(ruta))
    return ruta


def _pdf_b(ruta: Path) -> Path:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(ruta))
    c.drawString(72, 720, 'Resumen ejecutivo: el plan de inversiones de la sede propone tres obras de remodelacion.')
    c.showPage()
    c.save()
    return ruta


def antecedentes_sinteticos(tmp_path: Path) -> Path:
    """La configuración de la 116 de otra empresa, inventada: su cartera, sus obras extraídas, su informe en Word y en
    PDF, su SICODI con una hoja de datos crudos y su cálculo del VNR."""
    d = tmp_path / 'antecedentes'
    d.mkdir()
    cartera = _libro(d / 'evaluacion_alt1.xlsx', {'Costos de Inversion': [
        ['ITEM', 'ALIMENTADOR', 'AÑO INVERSIÓN', 'NOMBRE DE PROYECTO', 'Costo de Inversión Distribucion US$',
         'Costo de Inversión Total US$'],
        [1, 'QX-01', 2029, 'Remodelación por antigüedad del alimentador QX-01', 1000.0, 1000.0],
        [2, 'QX-02', 2027, 'Instalación de regulador de tensión en QX-02', 250.5, 250.5]]})
    obras = d / 'obras_pide.csv'
    obras.write_text('pide,codigo,tipo,sede,sistema,set,alimentador,anio,plazo,costo,moneda,alternativa,elegida,'
                     'descartadas,motivo,fichero,hoja,fila\n'
                     f'PIDE 2030,OB-1,remodelación,{SEDE_B},Sistema Remoto Urbano,SET Colina Alta,QX-01,2029,corto,'
                     '1000,US$,alternativa 01,sí,,,X:/no/sale.xlsx,Costos,2\n', encoding='utf-8')
    filas_crudas = [['armado', 'costo']] + [[f'A{i}', float(i)] for i in range(12)]
    sicodi = _libro(d / 'BD_SICODI_consultas.xlsx', {
        'Reporte': [['Partida', 'Costo unitario US$'], ['Poste de concreto 13 m', 412.5], ['Conductor AAAC 70', 2.8]],
        'Data_Armados': filas_crudas})
    vnr = _libro(d / 'calculo_vnr.xlsx', {'Resumen VNR': [['Instalación', 'VNR US$'], ['Redes MT', 125000.0]]})
    informe = _informe_b(d / 'informe_pide.docx')
    pdf = _pdf_b(d / 'resumen.pdf')
    base = {'empresa': EMPRESA_B, 'periodo': '2030'}
    config = {'antecedentes': [
        {**base, 'ruta': str(cartera), 'entregable': 'pide', 'rol': 'aprobado', 'hoja': 'Costos de Inversion',
         'alternativa': 'ALT1', 'total_control': 1250.5, 'obras_csv': str(obras), 'informes': [str(informe), str(pdf)]},
        {**base, 'ruta': str(sicodi), 'entregable': 'vad', 'rol': 'referencia'},
        {**base, 'ruta': str(vnr), 'entregable': 'vnr', 'rol': 'referencia'},
        {**base, 'ruta': str(d / 'no_esta.xlsx'), 'entregable': 'pide', 'rol': 'referencia'}]}
    ruta = d / 'antecedentes.json'
    ruta.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
    return ruta


def test_072_rf102_los_antecedentes_se_leen_como_forma(tmp_path, monkeypatch):
    """072:RF-102 — la cartera da obras por año y el CAPEX de cada obra con su fila; el CSV, las obras por sede; el
    Word, sus secciones por título sin el índice ni la tabla de figuras; el PDF, sus páginas; el SICODI y el VNR, sus
    hojas por bloques, y la de datos crudos se omite y se nombra. Todo con ``uso: forma``."""
    monkeypatch.setattr(ee, 'TOPE_FILAS_HOJA', 10)
    registros, avisos = ee.estudios_de_antecedentes(antecedentes_sinteticos(tmp_path))
    cuenta = ee.recuento(registros)
    assert cuenta['obras'] == 3 and cuenta['capex'] == 3 and cuenta['sicodi'] == 2 and cuenta['pide'] >= 3, cuenta
    assert {r['uso'] for r in registros} == {'forma'}
    assert all(r['espacio'].startswith('antecedente ') for r in registros)
    capex = [r for r in registros if r['fuente'] == 'capex']
    assert any('fila 2' in r['texto'] and '1 000,00' in r['texto'] for r in capex), 'con su cita'
    assert any('coincide' in r['texto'] for r in capex), 'el total de control'
    secciones = {r['seccion'] for r in registros if r['fuente'] == 'pide'}
    assert {'Diagnóstico de la sede', 'Propuesta de obras', 'página 1'} <= secciones
    assert not any('........' in r['texto'] for r in registros), 'sin el índice ni la tabla de figuras'
    sicodi = [r for r in registros if r['fuente'] == 'sicodi']
    assert any('Poste de concreto' in r['texto'] for r in sicodi) and any('Redes MT' in r['texto'] for r in sicodi)
    assert any('Data_Armados' in a and 'omitida' in a for a in avisos)
    assert not any('X:/no/sale' in json.dumps(r['datos'], ensure_ascii=False) for r in registros), 'sin rutas'
    nombres = registros[0]['nombres']
    assert EMPRESA_B in nombres['empresa'] and SEDE_B in nombres['sede'] and 'SET Colina Alta' in nombres['set']
    assert {'QX01', 'QX-01'} <= set(nombres['alimentador'])


def test_072_rf102_cada_ejemplo_lleva_la_marca_y_sus_nombres_con_seudonimo(tmp_path):
    """072:RF-19, RF-102, RF-92 — el ejemplo de un antecedente dice que enseña la forma y no las cifras, y ni la
    empresa, ni la sede, ni la SET, ni el alimentador (escrito «QX-01» en el informe) quedan a la vista."""
    registros, _ = ee.estudios_de_antecedentes(antecedentes_sinteticos(tmp_path))
    ejemplos = cc.ejemplos_de_estudios(registros, sal=SAL)
    assert ejemplos and all(e['uso'] == 'forma' and e['entrada'].startswith(cc.USOS['forma']) for e in ejemplos)
    assert 'sus cifras no son de nuestra red' in cc.USOS['forma']
    texto = '\n'.join(e['entrada'] + e['salida'] for e in ejemplos)
    for nombre in (EMPRESA_B, SEDE_B, 'Colina Alta', 'QX-01', 'QX01', 'QX-02'):
        assert nombre not in texto, nombre
    assert all(cc.nombres_a_la_vista(e['entrada'] + e['salida'], cc._patrones(
        {'x': e['nombres_reales']}, SAL)) == [] for e in ejemplos)


def test_072_rf102_las_variantes_del_alimentador():
    assert ee.variantes_de_alimentador('QX01') == {'QX01', 'QX-01', 'QX 01', 'QX_01'}
    assert ee.variantes_de_alimentador('101') == {'101', '0101'}


def test_072_rf102_el_panel_mira_las_entradas_sin_leerlas_y_deduce_el_contenido(tmp_path):
    """072:RF-93, RF-102 — qué fuentes daría la configuración, sin leer los libros: el SICODI por su nombre y el VNR
    por su entregable; sin configuración, ninguna."""
    ruta = antecedentes_sinteticos(tmp_path)
    assert ee.fuentes_de_antecedentes(ruta) == {'obras', 'capex', 'pide', 'sicodi'}
    assert ee.fuentes_de_antecedentes(None) == set() and ee.fuentes_de_antecedentes(tmp_path / 'no.json') == set()
    assert ee._contenido({'entregable': 'vad'}, Path('BD_SICODI_x.xlsx')) == 'sicodi'
    assert ee._contenido({'entregable': 'vnr'}, Path('anexo.xlsx')) == 'vnr_calculo'
    assert ee._contenido({'entregable': 'vad'}, Path('costos.zip')) == ''
    assert ee._contenido({'entregable': 'vnr', 'contenido': 'sicodi'}, Path('a.xlsx')) == 'sicodi'


def test_072_rf102_un_antecedente_ilegible_se_dice_y_los_demas_siguen(tmp_path):
    ruta = antecedentes_sinteticos(tmp_path)
    config = json.loads(ruta.read_text(encoding='utf-8'))
    roto = tmp_path / 'antecedentes' / 'roto.xlsx'
    roto.write_bytes(b'esto no es un libro')
    config['antecedentes'].insert(0, {'ruta': str(roto), 'entregable': 'pide', 'empresa': EMPRESA_B, 'periodo': '2030'})
    ruta.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
    registros, avisos = ee.estudios_de_antecedentes(ruta)
    assert any(a.startswith('antecedente 1:') for a in avisos)
    assert ee.recuento(registros)['obras'] == 3


# -------------------------------------------------------------- RF-103: el PIT aprobado y los módulos de la biblioteca
def registro_con_pit(*, sin: str | None = None) -> RegistroNormativo:
    base = registro_sintetico(sin=sin)
    elementos = Regla(clave='pit.modificacion_2028_2032.elementos', articulo_o_anexo='Anexo 1', valor={
        'area': 'AD90', 'informe': 'INF-PIT-01', 'cuadros': {
            'agregan': [{'elemento': 'Transformador 60/22,9 kV de 25 MVA', 'instalacion_tipo': 'SET',
                         'instalacion_huella': 'h:5e1a', 'anio': 2029, 'titular_huella': 'h:77c2'}],
            'dan_de_baja': [{'elemento': 'Celda de línea de 60 kV', 'instalacion_tipo': 'SET',
                             'instalacion_huella': 'h:9f03', 'anio': 2030, 'titular_huella': 'h:77c2'}]}},
        cita_literal='Se aprueban los elementos del cuadro de obras del Área de Demanda.')
    modulo = Regla(clave='pit.modificacion_2028_2032.correccion_error_material', articulo_o_anexo='art. 2', valor={
        'elemento': 'Línea de 60 kV de 12 km', 'seccion': '4.2', 'informe': 'INF-PIT-02',
        'modulo_registrado': 'LT-060SIR0TC1240A', 'modulo_correcto': 'LT-060COS0TC1240A',
        'motivo': 'la zona es costa y no sierra', 'aprobada_en': 'el PIT 2025-2029'},
        cita_literal='Corríjase el error material del módulo registrado.')
    pit = Norma(acto='RES-PIT-APROBADO-2027', titulo='Modificación del Plan de Inversiones en Transmisión',
                estado_juridico='vigente_comprobada', vigencia_desde='2027-05-01', url='https://normas.invalid/pit',
                reglas=(elementos, modulo))
    return RegistroNormativo(normas={**base.normas, pit.acto: pit})


def test_072_rf103_el_pit_aprobado_y_los_modulos_salen_de_la_biblioteca():
    """072:RF-103 — cada cuadro de elementos del PIT aprobado es un estudio ``pit`` y cada módulo corregido uno de
    ``modulos_pit``, con la selección de módulos; marcados como norma. Sin ellos en la biblioteca no sale nada."""
    estudios = cc.estudios_de_la_biblioteca(registro_con_pit())
    pit = [e for e in estudios if e['fuente'] == 'pit']
    modulos = [e for e in estudios if e['fuente'] == 'modulos_pit']
    assert len(pit) == 2 and {e['seccion'] for e in pit} == {'Área AD90 · agregan', 'Área AD90 · dan_de_baja'}
    assert any('Transformador 60/22,9 kV' in e['texto'] and '2029' in e['texto'] for e in pit)
    assert len(modulos) == 2 and any('LT-060COS0TC1240A' in e['texto'] for e in modulos)
    assert any(e['documento'] == 'metodologia:modulos_pit' for e in modulos)
    assert {e['uso'] for e in estudios} == {'norma'}
    ejemplos = cc.ejemplos_de_estudios(estudios, sal=SAL)
    assert all(e['entrada'].startswith(cc.USOS['norma']) for e in ejemplos)
    assert cc.estudios_de_la_biblioteca(registro_sintetico()) == [], 'no se inventa un PIT'


def test_072_rf103_sin_pit_elaborado_basta_el_aprobado_y_sin_ninguno_no_sale(tmp_path):
    """072:RF-93, RF-103 — espacios sin PIT ni módulos: con el PIT aprobado de la biblioteca el corpus sale; sin él,
    no sale y dice que faltan ``pit`` y ``modulos_pit``."""
    raiz = tmp_path / 'web'
    for n in range(3):
        espacio_sintetico(raiz, n, sin=('pit', 'modulos_pit'))
    with pytest.raises(cc.CorpusConocimientoError) as e:
        _construir(tmp_path / 'sin', raiz)
    assert set(e.value.faltan) == {'pit', 'modulos_pit'}
    m = _construir(tmp_path / 'con', raiz, registro=registro_con_pit())
    assert m['por_fuente']['pit'] > 0 and m['por_fuente']['modulos_pit'] > 0


# ----------------------------------------------------------- 077:RF-78: las normas en el índice que construye la web
def test_077_rf78_construir_el_indice_ampliado_lleva_las_normas_y_los_estudios(tmp_path, espacios, monkeypatch):
    """077:RF-78, 072:RF-100 — ``construir`` del corpus ampliado (el camino con caché que usa la web) lleva cada regla
    de la biblioteca y los estudios; el de la 047 no lleva ninguno de los dos."""
    from convertersmartgrid.aplicacion.asistente import corpus_normativo, indice
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setattr(corpus_normativo, 'biblioteca', lambda repo, fecha=None: registro_sintetico())
    monkeypatch.setattr(indice, '_ficheros_de', lambda repo, corpus: [])
    monkeypatch.setattr(indice, 'huella', lambda repo, corpus=indice.CORPUS_047: 'h')
    cc.guardar_instantanea(ee.estudios_de(espacios))
    fuentes = [f.fuente for f in indice.construir(RAIZ, indice.CORPUS_AMPLIADO).frags]
    reglas = sum(len(n.reglas) for n in registro_sintetico().normas.values())
    assert sum(corpus_normativo.es_normativa(f) for f in fuentes) == reglas
    assert any(cc.es_de_estudio(f) for f in fuentes)
    assert [f.fuente for f in indice.construir(RAIZ, indice.CORPUS_047).frags] == []


def test_072_rf112_107_rf60_pide_y_pit_con_los_pasos_de_su_norma():
    """072:RF-90, RF-112; 107:RF-60 — con la biblioteca real, la metodología del PIDE y la del PIT que aprende el
    asistente son las de su propia norma (arts. 6.2 y 11.6 de la del PIDE; la secuencia de la Norma Tarifas), las
    mismas que responde el asistente, y no la secuencia escrita en el código."""
    from convertersmartgrid.aplicacion.asistente import corpus_normativo
    from convertersmartgrid.aplicacion.biblioteca_normativa import cargar_biblioteca
    from convertersmartgrid.aplicacion.procedimiento_pide import ejemplo_metodologia_pide
    registro = cargar_biblioteca(raiz=RAIZ)
    ejemplos, _ = cc.ejemplos_normativos(registro, '2026-12-06')
    met = {e['norma']: e for e in ejemplos if e['tipo'] == 'metodologia'}
    assert met['PIDE'] == ejemplo_metodologia_pide(registro)
    assert '6.2' in met['PIDE']['salida'] and '11.6' in met['PIDE']['salida']
    proc = corpus_normativo.procedimiento_del_registro(registro, 'pit', '2026-12-06')
    assert proc['existe'] and met['PIT']['salida'] == proc['respuesta']
    assert met['PIT']['citas'] and all(c.startswith('PIT:') and ' num. ' in c for c in met['PIT']['citas'])


# ---------------------------------------------------------------------- RF-189, RF-190 (21-12): el corpus desde la web
def test_072_rf189_el_error_del_guion_queda_en_su_json_para_que_la_web_diga_la_causa(tmp_path, monkeypatch):
    """072:RF-189 — el 21-12 la web dijo «El corpus de conocimiento no sale: None.»: el error iba solo a la consola y la
    web lee ``--output-json``. Ahora el error queda también en ese JSON, con el código 2."""
    sys.path.insert(0, str(RAIZ / 'tools'))
    import corpus_conocimiento as herramienta

    def roto(_args):
        raise OSError('sin el tokenizador en la caché')

    monkeypatch.setattr(herramienta, '_construir', roto)
    informe = tmp_path / 'informe.json'
    assert herramienta.main(['construir', '--destino', str(tmp_path / 'd'), '--output-json', str(informe)]) == 2
    assert 'sin el tokenizador en la caché' in json.loads(informe.read_text(encoding='utf-8'))['error']


def test_072_rf190_el_tokenizador_se_busca_tambien_en_la_cache_compartida_del_usuario(tmp_path, monkeypatch):
    """072:RF-190 — la web pone una caché de Hugging Face por copia del programa (vacía en una copia nueva); el
    tokenizador ya bajado en la caché del usuario no se veía y el corpus caía con «couldn't connect to huggingface.co».
    Se busca en las dos, sin red y sin repetir."""
    import transformers

    from convertersmartgrid.dominio import runtime_paths as rp

    propia = tmp_path / 'propia' / 'hub'
    monkeypatch.setenv('HF_HUB_CACHE', str(propia))
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path / 'usuario'))
    compartida = tmp_path / 'usuario' / '.cache' / 'huggingface' / 'hub'
    assert rp.caches_hf() == [propia, compartida]
    assert rp.caches_hf({'HF_HUB_CACHE': str(compartida)}) == [compartida]
    vistas: list[tuple[str, bool]] = []

    def cargar(nombre, revision=None, local_files_only=False, cache_dir=None):
        vistas.append((cache_dir, local_files_only))
        if Path(cache_dir) != compartida:
            raise OSError("We couldn't connect to 'https://huggingface.co'")
        return 'tokenizador'

    monkeypatch.setattr(transformers.AutoTokenizer, 'from_pretrained', staticmethod(cargar))
    tok, identidad = cc.tokenizador_base()
    assert tok == 'tokenizador' and identidad['id']
    assert vistas == [(str(propia), True), (str(compartida), True)]


def test_116_rf66_la_historia_de_los_planes_ensena_lo_que_consta():
    """116:RF-66 — las observaciones se cuentan por tema, periodo y empresa en su partición, y solo una comparación con una
    elegida y otra descartada es ejemplo de elección."""
    obs = [{'empresa': f'EMP_{k:010x}', 'periodo': '2017-2021', 'tarea': 'pit', 'temas': ['Demanda', 'Costos'][:1 + k % 2],
            'conclusion': 'subsanada' if k else 'no subsanada'} for k in range(3)]
    alt = [{'empresa': 'EMP_0000000001', 'periodo': '2017-2021', 'tarea': 'pit', 'grupo': g, 'tipos': t, 'kv': [60.0], 'mva': [],
            'km': [], 'elegida': e} for g, t, e in (('G1', ['SET nueva'], True), ('G1', ['Transformador'], False),
                                                    ('G2', ['Celdas'], None), ('G2', ['Transformador'], None))]
    ejemplos = cc.ejemplos_de_historia({'entrenamiento': obs, 'prueba': []}, {'entrenamiento': alt})
    por = {f: [e for e in ejemplos if e['forma'] == f] for f in {e['forma'] for e in ejemplos}}
    assert {f: len(v) for f, v in por.items()} == {'observaciones_tema': 2, 'observaciones_periodo': 1, 'observaciones_empresa': 3,
                                                   'alternativa_elegida': 1}
    demanda = next(e for e in por['observaciones_tema'] if '«Demanda»' in e['entrada'])
    assert '3 observaciones a 3 empresas' in demanda['salida'] and 'subsanada (2); no subsanada (1)' in demanda['salida']
    assert por['alternativa_elegida'][0]['salida'] == 'Se eligió: SET nueva (60 kV). Se descartó: Transformador (60 kV).'
    assert {e['particion'] for e in ejemplos} == {'entrenamiento'} and {e['fuente'] for e in ejemplos} <= set(cc.FUENTES_OPCIONALES)


def test_116_rf66_un_plan_entero_se_cuenta_una_vez():
    """116:RF-66 — la cuenta de un tema reúne las empresas de entrenamiento y validación en un solo ejemplo, y el periodo de
    examen se queda en prueba."""
    def fila(k, periodo):
        return {'empresa': f'EMP_{k:010x}', 'periodo': periodo, 'tarea': 'vad', 'temas': ['Demanda'], 'conclusion': 'subsanada'}
    e = cc.ejemplos_de_historia({'entrenamiento': [fila(1, '2022-2026')], 'validacion': [fila(2, '2022-2026')],
                                 'prueba': [fila(1, '2026-2030')]}, {})
    temas = [(x['particion'], x['salida'][:47]) for x in e if x['forma'] == 'observaciones_tema']
    assert temas == [('entrenamiento', 'En «Demanda» hubo 2 observaciones a 2 empresas '), ('prueba', 'En «Demanda» hubo 1 observaciones a 1 empresas ')]
    assert sorted(x['particion'] for x in e if x['forma'] == 'observaciones_empresa') == ['entrenamiento', 'prueba', 'validacion']


def test_072_rf191_lo_que_rotula_la_portada_sale_con_seudonimo(tmp_path):
    """072:RF-191 — un espacio que no declara su empresa ni su proyecto: la portada del Word los rotula, con el libro de
    costos, y no quedan en ninguna sección de lo que sale."""
    raiz = tmp_path / 'web'
    for n in range(3):
        espacio_sintetico(raiz, n)
    e = raiz / 'esp0'
    ws = json.loads((e / 'workspace.json').read_text(encoding='utf-8'))
    (e / 'workspace.json').write_text(json.dumps({**ws, 'datos_empresa': {}, 'pf_projects': {}}), encoding='utf-8')
    meta = json.loads((e / 'salida' / f'pide_{ALIMENTADORES[0]}.json').read_text(encoding='utf-8'))
    (e / 'salida' / 'portada.json').write_text(json.dumps(meta), encoding='utf-8')
    _docx(e / 'salida' / 'portada.docx', [
        ('Generalidades', ['Empresa: Luz Inventada del Valle', 'Proyecto de DIgSILENT: 2026_SISTEMA_INVENTADO',
                           'CAPEX: PROPUESTA INVENTADA 2027.xlsx. SHA256: 00ff. Hoja: Resumen.']),
        ('Conclusiones', ['Luz Inventada del Valle ejecuta la obra en el primer año del plan propuesto.'])], 'Estudio')
    _construir(tmp_path / 'corpus', raiz)
    texto = _texto_de(tmp_path / 'corpus' / 'colab') + _texto_de(tmp_path / 'corpus' / 'local')
    assert 'Empresa: ‹empresa-' in texto and 'CAPEX: ‹libro-' in texto
    for nombre in ('Inventada', 'INVENTAD'):
        assert nombre not in texto, nombre


def test_072_rf191_la_puerta_no_deja_salir_un_rotulo_sin_seudonimo(tmp_path, espacios, monkeypatch):
    """072:RF-191 — si un rótulo llega al final con su nombre, el corpus no sale y lo dice."""
    monkeypatch.setattr(cc, 'aplicar_seudonimos', lambda e, sal: dict(e))
    monkeypatch.setattr(cc, 'nombres_a_la_vista', lambda *a: [])
    e = espacios / 'esp0' / 'salida'
    _docx(e / f'pide_{ALIMENTADORES[0]}.docx', [(f'Sección {k}', [f'Empresa: Luz Inventada {k}', p['diag']])
                                                for k, p in enumerate(_PROSA)], 'Estudio')
    with pytest.raises(cc.CorpusConocimientoError, match='sin seudónimo'):
        _construir(tmp_path / 'corpus', espacios, informe=lambda *a, **k: {'motivos': []})
    assert not (tmp_path / 'corpus').exists()


def test_072_rf192_lo_del_plan_de_examen_no_entrena(tmp_path, espacios):
    """072:RF-192 — el periodo que el dataset deja solo en prueba: su acto y sus cuadros van a prueba, una norma general que
    lo menciona entrena, y sin periodo de examen todo sigue como antes."""
    reg = registro_con_pit()
    acto = 'RES-PIT-APROBADO-2027'
    reg.normas[acto] = Norma(**{**reg.normas[acto].__dict__, 'titulo': 'Modifica el Plan de Inversiones 2028-2032'})
    general = reg.normas['RES-PIT-001-2024']
    reg.normas[general.acto] = Norma(**{**general.__dict__, 'reglas': (Regla(**{
        **general.reglas[0].__dict__, 'interpretacion': 'Rige desde el proceso del plan 2028-2032.'}),)})
    obs = {p: [{'empresa': f'EMP_{k:010x}', 'periodo': q, 'tarea': 'pit', 'temas': ['Demanda'], 'conclusion': 'subsanada'}
               for k in range(3)] for p, q in (('entrenamiento', '2023-2027'), ('prueba', '2028-2032'))}
    assert cc.periodos_de_examen({'observaciones': obs}) == {'2028-2032'}
    m = _construir(tmp_path / 'c', espacios, registro=reg, historia={'observaciones': obs})
    assert m['periodos_de_examen'] == ['2028-2032']
    colab = _texto_de(tmp_path / 'c' / 'colab')
    prueba = (tmp_path / 'c' / 'local' / 'prueba.jsonl').read_text(encoding='utf-8')
    assert acto not in colab and acto in prueba
    assert 'Rige desde el proceso del plan 2028-2032' in colab
    libre = _construir(tmp_path / 'd', espacios, registro=reg)
    assert libre['periodos_de_examen'] == [] and acto in _texto_de(tmp_path / 'd' / 'colab')


def test_072_rf193_los_nombres_propios_del_texto_salen_con_seudonimo():
    """072:RF-193 — sedes, empresa y alimentadores que nadie declara se aprenden del texto y valen para todo su espacio; las
    palabras corrientes en mayúsculas («SET CONVENCIONAL») y el espacio vecino quedan igual."""
    textos = ['La SET VALLEHONDO y la subestación Nueva Lomaseca alimentan la zona. Se revisa la SET CONVENCIONAL.',
              'En Vallehondo y en lomas crece la carga; Energía Inventada S.A. opera el alimentador VHX-07 desde la costa.',
              'Una subestación convencional, otra nueva y otra convencional nueva: energía Inventada en LOMASECA, VHX-07 y VHX11.']
    regs = [{'fuente': 'pide', 'espacio': 'a', 'documento': 'd', 'seccion': str(k), 'datos': {}, 'texto': t, 'forma': 'informe',
             'nombres': {}, 'uso': 'forma'} for k, t in enumerate(textos)]
    regs.append({**regs[0], 'espacio': 'b', 'texto': 'La energía llega a Vallehondo sin más detalle en este otro informe.'})
    salidas = [e['salida'] for e in cc.ejemplos_de_estudios(regs, sal=SAL)]
    juntas = ' '.join(salidas[:3]).lower()
    for nombre in ('vallehondo', 'lomaseca', 'inventada', 'vhx'):
        assert nombre not in juntas, nombre
    assert 'SET CONVENCIONAL' in salidas[0] and 'crece la carga' in salidas[1]
    assert 'Vallehondo' in salidas[3]


def test_072_rf194_ni_tablas_por_cliente_ni_nombres_internos():
    """072:RF-194 — la tabla de tensiones por carga sale con su cantidad, mínimo y máximo; el nombre interno de una barra o un
    tramo, con seudónimo; una suma por moneda, por año o un tipo de transformador quedan como están."""
    datos = {'u_cargas': {'Planta_Inventada_SAC': 0.97, 'NODE_T_Persona_Inventada': 1.01, 'SU-480-Otra': 0.99},
             'inversion': {'US$': 1200.5}, 'por_anio': {'2027': 3.5}, 'cambia_tipo': {'SEC_10_77': 'TR_250kVA'},
             'desde': 'NODE_10_33_MI-927985_2'}
    r = {'fuente': 'obras', 'espacio': 'a', 'documento': 'd', 'seccion': 's', 'datos': datos, 'forma': 'informe', 'nombres': {},
         'texto': 'Refuerzo desde el nodo NODE_10_33_MI-927985_2 hasta SEC_10_77, con TR_SE20701 y un TR_250kVA.'}
    e = cc.ejemplos_de_estudios([r], sal=SAL)[0]
    todo = e['entrada'] + e['salida']
    for nombre in ('Inventada', 'Otra', '927985', 'SEC_10', 'SE20701'):
        assert nombre not in todo, nombre
    assert '"u_cargas":{"elementos":3,"maximo":1.01,"minimo":0.97}' in e['entrada']
    assert '"US$":1200.5' in e['entrada'] and '"2027":3.5' in e['entrada'] and 'TR_250kVA' in e['salida']
    barra = cc.seudonimo('NODE_10_33_MI-927985_2', 'elemento', SAL)
    assert barra in e['entrada'] and barra in e['salida'], 'la misma barra, el mismo seudónimo'


def test_072_rf193_la_serie_de_un_alimentador_declarado_vale_en_los_espacios_propios():
    """072:RF-193 — «QX103» en una tabla de otro espacio propio, con «QX101» declarado; «QX 3» no es de la serie."""
    base = {'fuente': 'pide', 'documento': 'd', 'seccion': 's', 'datos': {}, 'forma': 'informe'}
    regs = [{**base, 'espacio': 'a', 'nombres': {'alimentador': ['QX101']}, 'texto': 'El alimentador QX101 cumple la norma.'},
            {**base, 'espacio': 'b', 'nombres': {}, 'texto': '| SET | QX103 | 10,00 | 2,91 | con el cable QX 3 |'}]
    b = cc.ejemplos_de_estudios(regs, sal=SAL)[1]['salida']
    assert 'QX103' not in b and '‹alimentador-' in b and 'QX 3' in b


def test_072_rf196_ni_lugares_ni_codigos_ni_coordenadas_del_informe_de_otra_red():
    """072:RF-196 — lo que ningún rótulo anuncia: sedes tras SER o CT, la lista junto al código del sistema, una generadora sola,
    la errata de una sede, los códigos de alimentador, sistema y SED, y toda coordenada; las cifras y los métodos se quedan."""
    textos = ['7 | SER | SR9912 | SER San Inventado | 0.34 | 0.62\n3 | SE9925 | Lomaseca Rural, Rodrigo de Vallehondo, Quebrajal | 12',
              'La zona de Hondonada crece; GENINVENT ejecutó el mantenimiento y la VALLEHNDO, con la prueba de Jarque, cumple.',
              'QX201 | JX521347 | D | 20 | 39.3 | Cambio | POINT (-76.3487730182 -6.1989596597)\n| 412345.10 | 8765432.20 | 45.1234',
              'La transferencia a QXN102 (18 SED) deja 0.961 en la zona rural y el 35,37% de carga en la rural.']
    base = {'fuente': 'pide', 'espacio': 'a', 'documento': 'd', 'forma': 'informe', 'uso': 'forma'}
    regs = [{**base, 'seccion': f'{k}. ALTERNATIVAS DE TITULARIO', 'datos': {'lat': -6.19, 'n': 45}, 'nombres': {'alimentador': ['45']}, 'texto': t}
            for k, t in enumerate(textos)]
    normas = {'transferencia', 'cambio', 'prueba', 'seccion', 'estos', 'datos'}
    ejemplos = cc.ejemplos_de_estudios(regs, sal=SAL, vocabulario=normas)
    todo = ' '.join(e['entrada'] + e['salida'] for e in ejemplos)
    for nombre in ('Inventado', 'Lomaseca', 'Vallehondo', 'Quebrajal', 'Hondonada', 'GENINVENT', 'VALLEHNDO', 'TITULARIO', 'SR9912', 'SE9925',
                   'QX201', 'JX521347', 'QXN102', '-76.34', '-6.19', '8765432'):
        assert nombre not in todo, nombre
    for queda in ('Jarque', '0.961', '35,37%', '45.1234', cc.SIN_COORDENADAS, '18 SED'):
        assert queda in todo, queda
    norma = cc.ejemplos_de_estudios([{**regs[2], 'uso': 'norma', 'nombres': {}}], sal=SAL, vocabulario=normas)[0]
    assert 'QX201' in norma['salida'], 'lo que publica una norma no se toca'


def test_072_rf196_el_estudio_que_cita_el_plan_de_examen_va_a_prueba():
    """072:RF-196 — «aprobado en el PIT 2028–2032» en el informe de una red dice qué se aprobó: no entrena; la norma, sí."""
    e = {'documento': 'd', 'fuente': 'pide', 'uso': 'forma', 'entrada': '', 'salida': 'El banco aprobado en el PIT 2028 – 2032.'}
    r = cc.reservar_plan_de_examen([e, {**e, 'fuente': 'normas', 'uso': 'norma'}, {**e, 'salida': 'Otro banco.'}],
                                   registro_con_pit(), {'2028-2032'})
    assert [x.get('particion') for x in r] == ['prueba', None, None]


def test_072_rf197_un_alimentador_de_solo_cifras_no_borra_numeros():
    """072:RF-197 — «45» es el alimentador cuando va suelto o en un código, y no en «45.1234», «2,450.10» ni «45,3 %»."""
    from convertersmartgrid.aplicacion.asistente.calidad_dataset_rag import nombres_visibles
    patrones = cc._patrones({'alimentador': ['45', '450']}, SAL)
    texto = cc.seudonimizar('El 45 y el AL45 dan 45.1234, 2,450.10 y 45,3 % en 45/60.', patrones, SAL)
    assert texto.count('‹alimentador-') == 2, texto
    assert all(n in texto for n in ('45.1234', '2,450.10', '45,3 %', '45/60')), texto
    assert nombres_visibles(texto, ['45', '450']) == [] and nombres_visibles('el 45 cae', ['45']) == ['45']


def test_072_rf198_la_descripcion_de_la_obra_no_es_un_nombre():
    """072:RF-198 — «Proyecto» y la obra con sus cifras se leen; el nombre de una persona o empresa y los códigos, no."""
    obra = 'bancos 1×450 kvar en la troncal, en NODE_10_33_MI-927985_2 + sección AA24003D_10kV_FICHA en 5 tramos (3.26 km)'
    r = {'fuente': 'obras', 'espacio': 'a', 'documento': 'd', 'seccion': 's', 'datos': {'elegida': obra}, 'forma': 'ficha',
         'nombres': {'nombre': ['Proyecto', obra, 'Molino Inventado 2', 'la transferencia del operador de QX101 a QXN102']},
         'texto': f'Proyecto de refuerzo para Molino Inventado 2: {obra}; la transferencia del operador de QX101 a QXN102.'}
    e = cc.ejemplos_de_estudios([r], sal=SAL, vocabulario={'proyecto', 'refuerzo'})[0]
    assert 'Proyecto de refuerzo' in e['salida'] and 'bancos 1×450 kvar en la troncal' in e['salida']
    assert 'en 5 tramos (3.26 km)' in e['entrada'] and 'la transferencia del operador de ‹alimentador-' in e['salida']
    for nombre in ('Inventado', '927985', 'QX101', 'QXN102'):
        assert nombre not in e['entrada'] + e['salida'], nombre


def test_072_rf199_la_fuente_entera_en_prueba_no_bloquea_el_paquete(tmp_path, espacios, monkeypatch):
    """072:RF-199 — todo lo del PIT es del plan de examen: el corpus se construye y su paquete sale; sin plan de examen, o sin
    un solo ejemplo de la fuente, la auditoría lo rechaza."""
    _construir(tmp_path / 'c', espacios)
    colab = tmp_path / 'c' / 'colab'
    leer, manifiesto = cc.leer_particion, cc._manifiesto
    monkeypatch.setattr(cc, 'leer_particion', lambda d, p: ([r for r in leer(d, p)[0] if r['fuente'] != 'pit'], {}))
    with pytest.raises(cc.CorpusConocimientoError, match='falta pit'):
        cc.auditar_para_colab(colab)
    monkeypatch.setattr(cc, '_manifiesto', lambda c: {**manifiesto(c), 'periodos_de_examen': ['2028-2032']})
    assert cc.auditar_para_colab(colab)['ok'] is True
    monkeypatch.setattr(cc, '_manifiesto', lambda c: {**manifiesto(c), 'periodos_de_examen': ['2028-2032'],
                                                      'por_fuente': {**manifiesto(c)['por_fuente'], 'pit': 0}})
    with pytest.raises(cc.CorpusConocimientoError, match='falta pit'):
        cc.auditar_para_colab(colab)

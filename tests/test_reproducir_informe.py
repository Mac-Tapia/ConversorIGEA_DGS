"""Spec 086 (recorrido B): un informe emitido se reproduce con lo que guardó su corrida, sin DIgSILENT.

Datos sintéticos: los mismos modelos, casos e imágenes de 1×1 de las pruebas de la 017 y del libro de la 066.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import docx
import openpyxl
import pytest

from convertersmartgrid.adaptadores.informe_docx import (
    escribir_informe_estudio, escribir_informe_factibilidad, escribir_resumen_caso, escribir_resumen_estudios)
from convertersmartgrid.adaptadores.informes import Caso, Extremo, Potencia
from convertersmartgrid.adaptadores.libro_informe import ConfigLibro, generar_libro
from convertersmartgrid.adaptadores.reproduccion_comparar import reproducir
from convertersmartgrid.adaptadores.reproduccion_informe import CLAVE, CLAVE_LIBRO, SobreError, codificar, decodificar
from convertersmartgrid.dominio import traza
from test_informe_docx import _config, _estudio, _factibilidad, _resultado_sorteado
from test_libro_informe import PERFIL as PERFIL_LIBRO
from test_libro_informe import _excel_de_prueba
from test_libro_informe import _modelo as _modelo_libro

RAIZ = Path(__file__).resolve().parents[1]
HERRAMIENTA = RAIZ / 'tools' / 'reproducir_informe.py'


def _par(docx_ruta: Path) -> dict:
    return json.loads(docx_ruta.with_suffix('.json').read_text(encoding='utf-8'))


def _escribir_par(docx_ruta: Path, par: dict) -> None:
    docx_ruta.with_suffix('.json').write_text(json.dumps(par, ensure_ascii=False, indent=2), encoding='utf-8')


def _emitir_estudio(tmp_path: Path) -> Path:
    destino = tmp_path / 'salida' / 'informe_estudio_AL01_abcd1234.docx'
    with traza.en_traza('trabajo_de_prueba_0001'):
        escribir_informe_estudio(_config(tmp_path), destino, _estudio(tmp_path))
    return destino


def _emitir_factibilidad_con_libro(tmp_path: Path) -> Path:
    destino = tmp_path / 'salida' / 'informe_factibilidad_AL02_X_abcd1234.docx'
    escribir_informe_factibilidad(_config(tmp_path), destino, _factibilidad(tmp_path))
    _modelo_libro(tmp_path)
    imagenes = {'actual': {'tension': tmp_path / 'img.png'}}
    hecho = generar_libro(ConfigLibro.de_perfil(PERFIL_LIBRO, tmp_path), destino, _par(destino), imagenes,
                          ejecutar=_excel_de_prueba)
    assert hecho.ruta == destino.with_suffix('.xlsx')
    return destino


def _textos(ruta: Path) -> str:
    d = docx.Document(str(ruta))
    return '\n'.join([p.text for p in d.paragraphs] + [c.text for t in d.tables for f in t.rows for c in f.cells])


# --------------------------------------------------------------------------- el sobre al emitir
def test_086_rf167_el_informe_guarda_su_sobre_de_reproduccion(tmp_path):
    """086:RF-167 — el JSON par lleva las entradas del generador y las huellas de lo que leyó y de lo que emitió."""
    destino = _emitir_estudio(tmp_path)
    sobre = _par(destino)[CLAVE]
    assert sobre['generador'] == 'estudio' and sobre['version'] == 1
    assert {'config', 'datos'} <= set(decodificar(sobre['entradas']))
    assert len(sobre['huella_entradas']) == 64 and len(sobre['huella_documento']) == 64
    imagen = str(tmp_path / 'img.png')
    modelo = str(tmp_path / 'modelos' / 'estudio.docx')
    assert len(sobre['ficheros'][imagen]) == 64 and len(sobre['ficheros'][modelo]) == 64
    from convertersmartgrid import __version__
    assert sobre['programa'] == __version__


def test_086_rf167_codificacion_ida_y_vuelta_sin_perder_tipos(tmp_path):
    """086:RF-167 — tuplas, fechas, rutas, claves que no son texto, reales no finitos y casos vuelven tal cual."""
    caso = Caso('Sin proyecto', True, fuente=Potencia(3000.5, 900.25),
                tension_min={'trifásica': Extremo(0.931, 'N0')}, tension_max=Extremo(1.0, 'CAB'))
    valor = {'caso': caso, 'tupla': (1, 2.5, 'x'), 'fecha': date(2026, 12, 5), 'hora': datetime(2026, 12, 5, 8, 30),
             'ruta': tmp_path / 'img.png', 'anios': {2027: 'a', 2028: (None, True)}, 'nan': math.nan,
             'lista': [{'__tupla__': 'clave que parece una marca'}], 'inf': -math.inf}
    vuelta = decodificar(json.loads(json.dumps(codificar(valor))))
    assert vuelta['caso'] == caso and vuelta['tupla'] == (1, 2.5, 'x') and isinstance(vuelta['tupla'], tuple)
    assert vuelta['fecha'] == date(2026, 12, 5) and vuelta['hora'] == datetime(2026, 12, 5, 8, 30)
    assert vuelta['ruta'] == tmp_path / 'img.png' and vuelta['anios'] == {2027: 'a', 2028: (None, True)}
    assert math.isnan(vuelta['nan']) and vuelta['inf'] == -math.inf
    assert vuelta['lista'] == [{'__tupla__': 'clave que parece una marca'}]


def test_086_rf168_entradas_que_no_se_pueden_guardar_no_impiden_emitir(tmp_path):
    """086:RF-168 — el informe sale igual y el sobre dice por qué no se podrá reproducir."""
    destino = tmp_path / 'salida' / 'informe.docx'
    escribir_informe_estudio(_config(tmp_path), destino, _estudio(tmp_path, bancos=({'objeto': object()},)))
    assert destino.is_file()
    sobre = _par(destino)[CLAVE]
    assert 'entradas' not in sobre and 'object' in sobre['falta']
    resultado = reproducir(destino)
    assert resultado['estado'] == 'falta' and any('object' in f for f in resultado['faltan'])


@dataclass(frozen=True)
class _Ajena:
    x: int


def test_086_rf170_solo_se_reconstruyen_clases_del_programa(tmp_path):
    """086:RF-170 — un JSON par manipulado no hace importar ni construir clases de fuera del programa."""
    with pytest.raises(SobreError):
        decodificar({'__clase__': 'os:system', 'campos': {}})
    with pytest.raises(SobreError):
        decodificar(codificar(_Ajena(1)))


# --------------------------------------------------------------------------- reproducir y coincidir
def test_086_rf170_rf171_estudio_reproducido_coincide_sin_tocar_lo_emitido(tmp_path):
    """086:RF-170, 086:RF-171 — reconstruye entradas, huellas, casos y resultados del JSON par, regenera el Word con el
    mismo generador en otra carpeta y coincide; no abre DIgSILENT ni cambia un byte de lo emitido."""
    destino = _emitir_estudio(tmp_path)
    antes = {p.name: p.read_bytes() for p in destino.parent.iterdir()}
    carpeta = tmp_path / 'reproduccion'
    resultado = reproducir(destino, carpeta=carpeta)
    assert resultado['estado'] == 'coincide', resultado
    assert resultado['generador'] == 'estudio' and resultado['traza'] == 'trabajo_de_prueba_0001'
    assert resultado['diferencias'] == [] and resultado['faltan'] == []
    assert resultado['comprobado'] == {'entradas': True, 'ficheros': True, 'word': True, 'json': True, 'libro': None}
    assert resultado['casos'] == ['Sin proyecto', 'Con proyecto']
    assert (carpeta / destino.name).is_file() and _textos(carpeta / destino.name) == _textos(destino)
    assert {p.name: p.read_bytes() for p in destino.parent.iterdir()} == antes
    assert 'powerfactory' not in sys.modules


def test_086_rf169_rf171_factibilidad_con_su_libro_coincide(tmp_path):
    """086:RF-169, 086:RF-171 — el libro de la empresa guarda su plano y su plan; la reproducción rehace el plan con
    el Word regenerado y comprueba cada celda del libro emitido."""
    destino = _emitir_factibilidad_con_libro(tmp_path)
    par = _par(destino)
    assert par[CLAVE]['generador'] == 'factibilidad'
    libro = par[CLAVE_LIBRO]
    assert libro['plan']['escribir'] and len(libro['huella_libro']) == 64
    resultado = reproducir(destino)
    assert resultado['estado'] == 'coincide', resultado
    assert resultado['comprobado']['libro'] is True


@pytest.mark.parametrize('semilla', (3, 8))
def test_086_rf171_resumen_de_estudios_con_su_libro_coincide(tmp_path, semilla):
    """086:RF-171 — el resumen ejecutivo y su Excel, con resultados sorteados, se reproducen celda a celda."""
    destino = tmp_path / 'resumen.docx'
    escribir_resumen_estudios(destino, _resultado_sorteado(semilla), libro=True, tope=1)
    resultado = reproducir(destino)
    assert resultado['estado'] == 'coincide', resultado
    assert resultado['comprobado']['libro'] is True


def test_086_rf171_resumen_de_un_caso_coincide(tmp_path):
    """086:RF-171 — el resumen de un caso, con su libro."""
    datos = {'conclusiones': ['«Con proyecto»: sin violaciones.'], 'cabecera': ['Alimentador', 'V mín.'],
             'filas': [['AL01', '0,961'], ['AL02', '0,958']]}
    destino = tmp_path / 'caso.docx'
    escribir_resumen_caso(destino, datos, project='P', libro=True)
    assert reproducir(destino)['estado'] == 'coincide'


# --------------------------------------------------------------------------- qué difiere y por qué
def _por_que(resultado: dict) -> str:
    return ' | '.join(d['por_que'] for d in resultado['diferencias'])


def test_086_rf172_word_editado_despues_de_emitir(tmp_path):
    """086:RF-172 — el Word emitido ya no es el de la emisión: lo dice y enseña el texto que cambió."""
    destino = _emitir_estudio(tmp_path)
    d = docx.Document(str(destino))
    d.add_paragraph('Párrafo que escribió alguien a mano.')
    d.save(str(destino))
    resultado = reproducir(destino)
    assert resultado['estado'] == 'difiere'
    word = next(x for x in resultado['diferencias'] if x['que'] == 'word')
    assert 'se editó después de emitirse' in word['por_que']
    assert any('Párrafo que escribió alguien a mano.' in linea for linea in word['detalle'])


def test_086_rf172_entradas_alteradas_en_el_json_par(tmp_path):
    """086:RF-172 — una cifra cambiada en las entradas guardadas rompe su huella y el Word regenerado difiere."""
    destino = _emitir_estudio(tmp_path)
    par = _par(destino)
    texto = json.dumps(par[CLAVE]['entradas'])
    assert '0.91' in texto
    par[CLAVE]['entradas'] = json.loads(texto.replace('0.91', '0.81', 1))
    _escribir_par(destino, par)
    resultado = reproducir(destino)
    assert resultado['estado'] == 'difiere'
    assert 'entradas guardadas cambiaron después de la emisión' in _por_que(resultado)
    assert resultado['comprobado']['entradas'] is False


def test_086_rf172_rf173_imagen_cambiada_o_ausente(tmp_path):
    """086:RF-172, 086:RF-173 — una imagen que el generador leyó y ya no es la misma se nombra; si ya no está, falta."""
    destino = _emitir_estudio(tmp_path)
    imagen = tmp_path / 'img.png'
    imagen.write_bytes(imagen.read_bytes() + b'\x00')
    resultado = reproducir(destino)
    assert resultado['estado'] == 'difiere' and str(imagen) in _por_que(resultado)
    imagen.unlink()
    resultado = reproducir(destino)
    assert resultado['estado'] == 'falta' and any(str(imagen) in f for f in resultado['faltan'])


def test_086_rf172_generador_distinto_al_de_la_emision(tmp_path, monkeypatch):
    """086:RF-172 — con las mismas entradas y el Word intacto, si el generador de hoy escribe otra cosa se dice que el
    generador cambió, con la versión de la emisión y la de hoy."""
    destino = _emitir_estudio(tmp_path)
    from convertersmartgrid.adaptadores import informe_docx

    original = informe_docx.redactar_tension
    monkeypatch.setattr(informe_docx, 'redactar_tension', lambda *a, **k: original(*a, **k) + ' Frase nueva.')
    resultado = reproducir(destino)
    assert resultado['estado'] == 'difiere'
    word = next(x for x in resultado['diferencias'] if x['que'] == 'word')
    assert 'el generador de hoy no escribe el Word de la emisión' in word['por_que']
    assert any('Frase nueva.' in linea for linea in word['detalle'])


def test_086_rf172_libro_editado_despues_de_emitir(tmp_path):
    """086:RF-172 — una celda del libro cambiada a mano se nombra con su hoja y su celda."""
    destino = _emitir_factibilidad_con_libro(tmp_path)
    ruta = destino.with_suffix('.xlsx')
    libro = openpyxl.load_workbook(ruta)
    libro['Informe']['C4'] = 'OTRO CLIENTE'
    libro.save(ruta)
    resultado = reproducir(destino)
    assert resultado['estado'] == 'difiere'
    diferencia = next(x for x in resultado['diferencias'] if x['que'] == 'libro')
    assert 'se editó después de emitirse' in diferencia['por_que']
    assert any('Informe!C4' in linea for linea in diferencia['detalle'])


def test_086_rf172_resumen_con_libro_editado(tmp_path):
    """086:RF-172 — en el libro que escribe el propio resumen, la celda cambiada también se nombra."""
    destino = tmp_path / 'resumen.docx'
    escribir_resumen_estudios(destino, _resultado_sorteado(3), libro=True)
    libro = openpyxl.load_workbook(destino.with_suffix('.xlsx'))
    libro['Resumen']['B1'] = 'Otro proyecto'
    libro.save(destino.with_suffix('.xlsx'))
    resultado = reproducir(destino)
    assert resultado['estado'] == 'difiere'
    assert any('Resumen!B1' in linea for x in resultado['diferencias'] for linea in x['detalle'])


# --------------------------------------------------------------------------- lo que falta
def test_086_rf173_dice_que_falta_sin_regenerar_a_medias(tmp_path):
    """086:RF-173 — sin JSON par, sin sobre (un informe anterior o de un generador que no lo guarda, como los módulos
    del PIDE), sin el Word o sin el sobre del libro: dice qué falta y no regenera nada."""
    carpeta = tmp_path / 'reproduccion'
    suelto = tmp_path / 'suelto.docx'
    docx.Document().save(str(suelto))
    r = reproducir(suelto, carpeta=carpeta)
    assert r['estado'] == 'falta' and any('JSON par' in f for f in r['faltan'])

    destino = _emitir_estudio(tmp_path)
    par = _par(destino)
    del par[CLAVE]
    par['modulo'] = 'diagnostico'
    _escribir_par(destino, par)
    r = reproducir(destino, carpeta=carpeta)
    assert r['estado'] == 'falta' and any('sobre de reproducción' in f for f in r['faltan'])

    (tmp_path / 'b').mkdir()
    destino = _emitir_factibilidad_con_libro(tmp_path / 'b')
    par = _par(destino)
    del par[CLAVE_LIBRO]
    _escribir_par(destino, par)
    r = reproducir(destino, carpeta=carpeta)
    assert r['estado'] == 'falta' and any('sobre del libro' in f for f in r['faltan'])

    destino.unlink()
    r = reproducir(destino.with_suffix('.json'), carpeta=carpeta)
    assert r['estado'] == 'falta' and any('Word emitido' in f for f in r['faltan'])
    assert not carpeta.exists() or not any(carpeta.iterdir())


# --------------------------------------------------------------------------- la herramienta
def _herramienta(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HERRAMIENTA), *args], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', cwd=str(RAIZ), timeout=300, check=False)


def test_086_rf170_herramienta_responde_y_da_su_codigo_de_salida(tmp_path):
    """086:RF-170 — ``--help`` sin DIgSILENT; 0 si coincide, 2 si difiere, 1 si falta, y ``--json`` legible."""
    ayuda = _herramienta('--help')
    assert ayuda.returncode == 0 and 'Reproduce' in ayuda.stdout
    destino = _emitir_estudio(tmp_path)
    hecho = _herramienta(str(destino))
    assert hecho.returncode == 0, hecho.stdout + hecho.stderr
    assert 'coincide' in hecho.stdout
    salida = tmp_path / 'r.json'
    assert _herramienta(str(destino), '--json', str(salida)).returncode == 0
    assert json.loads(salida.read_text(encoding='utf-8'))['estado'] == 'coincide'
    d = docx.Document(str(destino))
    d.add_paragraph('A mano.')
    d.save(str(destino))
    difiere = _herramienta(str(destino))
    assert difiere.returncode == 2 and 'difiere' in difiere.stdout and 'A mano.' in difiere.stdout
    falta = _herramienta(str(tmp_path / 'no_existe.docx'))
    assert falta.returncode == 1 and 'falta' in falta.stdout

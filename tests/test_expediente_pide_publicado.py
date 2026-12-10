"""Spec 116, RF-25 y RF-26: el expediente publicado de un PIDE vigente leído como antecedente del nuevo: sus formatos F01
a F15 de la Norma Criterios y Metodología de Planificación para la Elaboración del Plan de Inversión en Distribución
Eléctrica (prepublicada), Anexo, capítulo 4, su cartera y sus modelos de DIgSILENT como referencia, sin abrir
DIgSILENT; lo que no trae, hueco con su motivo.

Con expedientes inventados; la prueba real lee los expedientes de la configuración local (``CSG_EXPEDIENTES_PIDE``,
fuera de git) con el mismo lector.
"""
from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')
pytest.importorskip('python_calamine')

from convertersmartgrid.adaptadores import expediente_pide_publicado as lector  # noqa: E402


def _libro(ruta: Path, hojas: dict[str, list[list]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for nombre, filas in hojas.items():
        ws = wb.create_sheet(nombre)
        for f in filas:
            ws.append(f)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta


def _expediente(raiz: Path, *, sin: tuple[int, ...] = (), roto: tuple[int, ...] = ()) -> Path:
    """Un expediente inventado: F01 a F15 bajo una carpeta que nombra otros números, un modelo de DIgSILENT y la
    cartera de inversiones con una obra."""
    exp = raiz / 'expediente'
    carpeta = exp / 'Anexo 01 Formatos N° 08 al N° 15 (por sede)'
    for n in range(1, 16):
        if n in sin:
            continue
        destino = carpeta / f'FORMATO {n} EMPRESA.xlsx'
        if n in roto:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(b'no es un libro')
            continue
        _libro(destino, {f'Formato N°{n}': [['Formato', n], [], ['Alimentador', 'Año', 'Valor'], ['AL01', 2027, n]],
                         'Vacía': []})
    (exp / 'red AD02.pfd').write_bytes(b'pfd-binario')
    _libro(exp / 'Inversiones PIDE.xlsx', {'Cartera': [['Código', 'Alimentador', 'Año', 'Costo total'],
                                                       ['P1', 'AL01', 2027, 1500.0], ['Total', None, None, 1500.0]]})
    return exp


def _huellas(raiz: Path) -> dict[str, tuple[str, int]]:
    return {p.relative_to(raiz).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in raiz.rglob('*') if p.is_file()}


def test_formato_por_el_nombre_del_fichero_no_por_su_carpeta():
    """116:RF-25 — «Formatos N° 08 al N° 15» es una carpeta, no el F08; los del PIT (F-100, F-205) no son del PIDE."""
    assert lector.formato_de('Anexo 01 Formatos N° 08 al N° 15/FORMATO 8 EMPRESA.xlsx') == 8
    assert lector.formato_de('Formatos N° 08 al N° 15/VALORIZACION SEDE.xlsx') is None
    assert lector.formato_de('Anexo 04 - Formato 10 PIDE.xlsx') == 10
    assert lector.formato_de('F-03.xlsm') == 3
    assert lector.formato_de('01_Demanda/F-100_AD01.xlsx') is None and lector.formato_de('F-205.xlsx') is None
    assert lector.formato_de('FORMATO 10.pdf') is None


def test_lee_los_quince_formatos_el_modelo_y_la_cartera_con_su_huella(tmp_path):
    """116:RF-25 — los quince formatos con sus hojas y su cabecera, el modelo de DIgSILENT como referencia por su
    huella y la cartera con su obra; la huella del material cambia si cambia un formato."""
    exp = _expediente(tmp_path)
    leido = lector.leer_expediente([exp], periodo='P2')
    assert leido['huecos'] == [] and sorted(leido['formatos']) == [f'F{n:02d}' for n in range(1, 16)]
    f08 = leido['formatos']['F08']
    assert f08['estado'] == 'leido' and f08['libros'][0]['ruta'].endswith('FORMATO 8 EMPRESA.xlsx')
    hoja = next(h for h in f08['libros'][0]['hojas'] if h['hoja'] == 'Formato N°8')
    assert hoja['filas'] == 4 and hoja['encabezado'] == ['Formato', '8']
    assert [h['hoja'] for h in f08['libros'][0]['hojas'] if h['vacia']] == ['Vacía']
    assert leido['modelos'] == [{'ruta': 'red AD02.pfd', 'bytes': 11, 'formato': 'pfd',
                                 'huella': hashlib.sha256(b'pfd-binario').hexdigest(), 'uso': 'referencia'}]
    assert [(o['codigo'], o['anio'], o['costo']) for o in leido['cartera']['obras']] == [('P1', 2027, 1500.0)]
    assert len(leido['huella']) == 64 and leido['huella'] == lector.leer_expediente([exp])['huella']
    _libro(exp / 'Anexo 01 Formatos N° 08 al N° 15 (por sede)' / 'FORMATO 8 EMPRESA.xlsx',
           {'Formato N°8': [['Formato', 8], ['AL01', 2027, 99]]})
    assert lector.leer_expediente([exp])['huella'] != leido['huella']


def test_lo_que_el_expediente_no_trae_queda_como_hueco_nombrado(tmp_path):
    """116:RF-26 — un formato que no está o que no se puede abrir es un hueco con su motivo, y una cartera sin obras
    también; nada se supone ni se rellena con ceros."""
    exp = _expediente(tmp_path, sin=(3,), roto=(5,))
    (exp / 'Inversiones PIDE.xlsx').unlink()
    leido = lector.leer_expediente([exp])
    huecos = {h['formato']: h['motivo'] for h in leido['huecos'] if 'formato' in h}
    assert set(huecos) == {'F03', 'F05'}
    assert 'no trae' in huecos['F03'] and 'no se pudo abrir' in huecos['F05']
    assert leido['formatos']['F03'] == {'estado': 'hueco', 'motivo': huecos['F03'], 'libros': []}
    assert leido['formatos']['F05']['estado'] == 'hueco' and 'hojas' not in leido['formatos']['F05']['libros'][0]
    assert leido['cartera']['obras'] == [] and any(h.get('que') == 'cartera' for h in leido['huecos'])
    with pytest.raises(lector.ExpedienteError):
        lector.leer_expediente([tmp_path / 'no-esta'])


def test_116_rf25_el_guion_de_antecedentes_lee_el_expediente(tmp_path, capsys):
    """116:RF-25, RF-26 — ``tools/antecedentes.py --expediente-pide`` lee el expediente con este lector: dice los
    formatos leídos, nombra cada hueco y guarda la lectura con su huella."""
    from apoyo import cargar_herramienta

    guion = cargar_herramienta('antecedentes.py', 'antecedentes_expediente')
    exp = _expediente(tmp_path, sin=(3,))
    salida = tmp_path / 'lectura.json'
    assert guion.main(['--expediente-pide', str(exp), '--periodo', '2025-2029', '--salida', str(salida)]) == 0
    texto = capsys.readouterr().out
    assert 'F01' in texto and 'hueco F03:' in texto and 'no trae' in texto
    assert json.loads(salida.read_text(encoding='utf-8'))['huella'] == lector.leer_expediente([exp])['huella']
    assert guion.main(['--expediente-pide', str(tmp_path / 'no-esta')]) == 1


def test_un_formato_dentro_de_un_zip_se_lee_sin_extraerlo_a_disco(tmp_path):
    """116:RF-25 — un formato publicado dentro de un ZIP se lee desde el ZIP, con la huella de su directorio central,
    sin dejar nada extraído."""
    libro = _libro(tmp_path / 'tmp' / 'F.xlsx', {'Formato N°10': [['Código', 'Alimentador', 'Año', 'Costo total'],
                                                                   ['P9', 'AL02', 2028, 90.0]]})
    z = tmp_path / 'pub' / 'Expediente.zip'
    z.parent.mkdir()
    with zipfile.ZipFile(z, 'w') as zf:
        zf.write(libro, 'Formatos/FORMATO 10 EMPRESA.xlsx')
    leido = lector.leer_expediente([z])
    f10 = leido['formatos']['F10']
    assert f10['estado'] == 'leido' and f10['libros'][0]['ruta'] == 'Expediente.zip::Formatos/FORMATO 10 EMPRESA.xlsx'
    assert f10['libros'][0]['huella'].startswith('crc32:')
    assert sorted(p.name for p in (tmp_path / 'pub').iterdir()) == ['Expediente.zip']


def test_el_expediente_oficial_solo_se_lee(tmp_path):
    """116:RF-25 — las fuentes oficiales nunca se abren con COM ni se modifican: el expediente queda byte a byte y con
    su fecha, y el lector no importa nada de automatización de Office."""
    exp = _expediente(tmp_path)
    antes = _huellas(exp)
    lector.leer_expediente([exp])
    assert _huellas(exp) == antes
    fuente = Path(lector.__file__).read_text(encoding='utf-8')
    assert 'win32com' not in fuente and 'Dispatch(' not in fuente


@pytest.mark.skipif(not os.environ.get('CSG_EXPEDIENTES_PIDE'),
                    reason='sin CSG_EXPEDIENTES_PIDE: la configuración local de los expedientes PIDE (fuera de git)')
def test_expedientes_reales_con_el_mismo_lector():
    """116:RF-25, 116:RF-26 — los expedientes PIDE de la configuración local, leídos con el mismo lector: cada formato
    leído o hueco con su motivo, los modelos con su huella y la huella del material estable entre dos lecturas."""
    cfg = Path(os.environ['CSG_EXPEDIENTES_PIDE'])
    expedientes = json.loads(cfg.read_text(encoding='utf-8'))['expedientes']
    assert expedientes, 'la configuración no declara expedientes'
    for e in expedientes:
        leido = lector.leer_expediente(e['rutas'], periodo=e.get('periodo'))
        assert leido['ausentes'] == [], e.get('periodo')
        assert sorted(leido['formatos']) == [f'F{n:02d}' for n in range(1, 16)]
        for f, d in leido['formatos'].items():
            assert d['estado'] == 'leido' or (d['estado'] == 'hueco' and d['motivo']), (e.get('periodo'), f)
        assert all(len(m['huella']) == 64 and m['uso'] == 'referencia' for m in leido['modelos'])
        assert lector.leer_expediente(e['rutas'])['huella'] == leido['huella']

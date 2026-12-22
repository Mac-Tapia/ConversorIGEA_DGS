"""Spec 116, T7 (RF-18) — el corpus regulatorio de todas las distribuidoras con su índice por huella: lo ya bajado no se
baja otra vez, lo cortado se reanuda desde su último byte y un mismo contenido en dos URL se guarda una sola vez. Sitio
simulado, empresas y periodos inventados: nada sale a la red."""
from __future__ import annotations

import json

import pytest
from apoyo import cargar_herramienta

from convertersmartgrid.aplicacion import corpus_regulatorio as cr


class _Sitio:
    """Un sitio del regulador simulado: sirve sus ficheros, cuenta lo que se le pide y puede cortar una descarga."""

    def __init__(self, ficheros: dict[str, bytes]):
        self.ficheros, self.pedidos, self.cortar = dict(ficheros), [], set()

    def obtener(self, url, desde):
        self.pedidos.append((url, desde))
        cuerpo = self.ficheros[url]
        if url in self.cortar:
            self.cortar.discard(url)

            def corta():
                yield cuerpo[:len(cuerpo) // 2]
                raise ConnectionResetError('conexión cortada')
            return 200, corta()
        return (206, iter([cuerpo[desde:]])) if desde else (200, iter([cuerpo[:3], cuerpo[3:]]))


def _catalogo():
    base = 'https://regulador.invalid/'
    return {'publicados': [
        {'url': base + 'pit/emp_a/2025/f100.xlsx', 'empresa': 'Empresa A', 'periodo': '2025-2029',
         'clase': 'pit_proceso'},
        {'url': base + 'sup/2026-06.pdf', 'empresa': 'Empresa B', 'periodo': '2026-06', 'clase': 'pit_supervision'},
        {'url': base + 'san/res-001.pdf', 'empresa': 'Empresa B', 'periodo': '2024', 'clase': 'sancion'},
        {'url': base + 'san/copia-res-001.pdf', 'empresa': 'Empresa B', 'periodo': '2024', 'clase': 'sancion'},
        {'url': base + 'vad/emp_c/calculo.zip', 'empresa': 'Empresa C', 'periodo': '2027-2031', 'clase': 'vad'}]}


def _sitio():
    base = 'https://regulador.invalid/'
    return _Sitio({base + 'pit/emp_a/2025/f100.xlsx': b'F100' * 100, base + 'sup/2026-06.pdf': b'%PDF supervision',
                   base + 'san/res-001.pdf': b'%PDF multa y calculo', base + 'san/copia-res-001.pdf':
                   b'%PDF multa y calculo', base + 'vad/emp_c/calculo.zip': b'PK' + bytes(range(256)) * 8})


def test_116_rf18_lo_ya_bajado_con_su_huella_no_se_baja_otra_vez(tmp_path):
    """116:RF-18 — la primera vez se baja todo, uno a uno, y el índice guarda URL, fichero, tamaño, fecha y sha256 y
    lista las empresas y periodos; la segunda no se pide nada. Si un fichero pierde su huella (se dañó), solo ese se
    baja otra vez. El mismo contenido publicado en dos URL se guarda una vez."""
    sitio = _sitio()
    publicados = cr.leer_catalogo(_catalogo())
    r = cr.descargar(publicados, tmp_path, obtener=sitio.obtener, ahora=lambda: '2026-12-09T00:00:00+00:00')
    assert len(r['bajados']) == 4 and r['repetidos'] == ['https://regulador.invalid/san/copia-res-001.pdf']
    assert not r['fallidos'] and len(sitio.pedidos) == 5
    indice = cr.leer_indice(tmp_path)
    e = indice['ficheros']['https://regulador.invalid/san/copia-res-001.pdf']
    assert e['fichero'] == indice['ficheros']['https://regulador.invalid/san/res-001.pdf']['fichero']
    assert len(e['sha256']) == 64 and e['tamano'] == len(b'%PDF multa y calculo') and e['fecha'].startswith('2026')
    res = cr.resumen(indice)
    assert res['empresas'] == ['Empresa A', 'Empresa B', 'Empresa C']
    assert res['periodos']['Empresa B'] == ['2024', '2026-06'] and res['por_clase']['sancion'] == 2
    sitio.pedidos.clear()
    r2 = cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    assert sitio.pedidos == [] and len(r2['ya_estaban']) == 5 and not r2['bajados']
    danado = tmp_path / indice['ficheros']['https://regulador.invalid/sup/2026-06.pdf']['fichero']
    danado.write_bytes(b'otro')
    r3 = cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    assert [u for u, _ in sitio.pedidos] == ['https://regulador.invalid/sup/2026-06.pdf'] and len(r3['bajados']) == 1
    assert danado.read_bytes() == b'%PDF supervision'


def test_116_rf18_un_fichero_de_la_nube_que_no_se_deja_leer_no_corta_la_descarga(tmp_path, monkeypatch):
    """116:RF-18 — en una carpeta de la nube un fichero ya bajado puede no dejarse leer (Google Drive en streaming, 21-12:
    «Invalid argument» tras dos horas de descarga): con su tamaño intacto cuenta como bajado y no se pide otra vez; con el
    tamaño cambiado se baja de nuevo."""
    sitio = _sitio()
    publicados = cr.leer_catalogo(_catalogo())
    cr.descargar(publicados, tmp_path, obtener=sitio.obtener)

    def sin_leer(_ruta):
        raise OSError(22, 'Invalid argument')

    monkeypatch.setattr(cr, '_sha', sin_leer)
    sitio.pedidos.clear()
    r = cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    assert sitio.pedidos == [] and len(r['ya_estaban']) == 5
    indice = cr.leer_indice(tmp_path)
    (tmp_path / indice['ficheros']['https://regulador.invalid/sup/2026-06.pdf']['fichero']).write_bytes(b'corto')
    monkeypatch.undo()
    cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    assert [u for u, _ in sitio.pedidos] == ['https://regulador.invalid/sup/2026-06.pdf']


def test_116_rf18_un_fichero_presente_sin_indice_que_no_se_deja_leer_no_corta_la_descarga(tmp_path, monkeypatch):
    """116:RF-18 — el fichero que ya está en su ruta sin estar en el índice se adopta por su huella; si la nube no deja
    leerlo (21-12, segunda caída tras horas de descarga), queda en los fallidos con su motivo y los demás se bajan."""
    sitio = _sitio()
    publicados = cr.leer_catalogo(_catalogo())
    cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    (tmp_path / cr.INDICE).unlink()
    real = cr._sha

    def sin_leer(ruta):
        if not str(ruta).endswith('.part'):
            raise OSError(22, 'Invalid argument')
        return real(ruta)

    monkeypatch.setattr(cr, '_sha', sin_leer)
    r = cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    fallidos = {f['url'] for f in r['fallidos']}
    assert fallidos and all('no se pudo leer' in f['motivo'] for f in r['fallidos'])
    monkeypatch.undo()
    r = cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    assert set(r['adoptados']) == fallidos and not r['fallidos']


def test_116_rf18_una_descarga_cortada_se_reanuda_desde_su_ultimo_byte(tmp_path):
    """116:RF-18 — si el sitio corta la descarga, queda el ``.part`` y el fallo con su motivo; la siguiente vuelta pide
    solo el resto (``desde`` = lo que ya tenía) y el fichero sale entero, con su huella."""
    sitio = _sitio()
    url = 'https://regulador.invalid/vad/emp_c/calculo.zip'
    sitio.cortar.add(url)
    publicados = [p for p in cr.leer_catalogo(_catalogo()) if p.url == url]
    r = cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    mitad = len(sitio.ficheros[url]) // 2
    assert r['fallidos'] == [{'url': url, 'motivo': 'conexión cortada', 'parcial': mitad}]
    r = cr.descargar(publicados, tmp_path, obtener=sitio.obtener)
    assert sitio.pedidos == [(url, 0), (url, mitad)] and r['bajados'] == [url]
    fichero = tmp_path / cr.leer_indice(tmp_path)['ficheros'][url]['fichero']
    assert fichero.read_bytes() == sitio.ficheros[url] and not list(tmp_path.rglob('*.part'))


@pytest.mark.parametrize('cambio, campo', [
    (lambda c: c['publicados'][0].update(clase='otra'), 'publicados[0].clase'),
    (lambda c: c['publicados'][1].pop('empresa'), 'publicados[1]: falta empresa'),
    (lambda c: c['publicados'].append(dict(c['publicados'][0])), 'publicados[5].url'),
])
def test_116_rf18_el_catalogo_se_valida_campo_a_campo(cambio, campo):
    """116:RF-18 — una clase desconocida, un campo que falta o una URL repetida (se bajaría dos veces) se nombran."""
    catalogo = _catalogo()
    cambio(catalogo)
    with pytest.raises(cr.CorpusError, match=campo.replace('[', r'\[').replace(']', r'\]')):
        cr.leer_catalogo(catalogo)


def test_116_t7_la_herramienta_resume_el_indice_sin_red(tmp_path, capsys):
    """116:RF-18 — ``tools/corpus_regulatorio.py --resumen`` lee el índice y dice empresas y periodos sin tocar la red."""
    cr.descargar(cr.leer_catalogo(_catalogo()), tmp_path, obtener=_sitio().obtener)
    guion = cargar_herramienta('corpus_regulatorio.py', 'corpus_regulatorio_t7')
    assert guion.main(['--carpeta', str(tmp_path), '--resumen']) == 0
    assert json.loads(capsys.readouterr().out)['empresas'] == ['Empresa A', 'Empresa B', 'Empresa C']

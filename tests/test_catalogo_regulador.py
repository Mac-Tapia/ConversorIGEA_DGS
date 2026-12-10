"""Spec 116, T7b (RF-18) — el catálogo de lo publicado por el regulador se arma recorriendo su sitio: los procesos del VAD
y del PIT desde sus páginas índice, las liquidaciones y las altas y bajas, los ciclos del VNR, la supervisión mensual del
PIT y las semillas conocidas, cada fichero con su clase, empresa y periodo. Sitio simulado, empresas y periodos
inventados: nada sale a la red."""
from __future__ import annotations

import json

import pytest

from convertersmartgrid.adaptadores.entrada import catalogo_regulador as cg
from convertersmartgrid.aplicacion import corpus_regulatorio as cr

W = 'https://www.osinergmin.gob.pe'
W2 = 'https://www2.osinergmin.gob.pe/GRT/Procesos-Regulatorios'
PR = W + '/seccion/institucional/regulacion-tarifaria/procesos-regulatorios'
VAD = PR + '/electricidad/vad'
SST = PR + '/electricidad/fijacion-SST-SCT'
ALTAS = PR + '/actividades-relacionadas/aprobacion-altas-bajas-2031'
VNR = PR + '/electricidad/vnr-distribucion'
CICLO = PR + '/actividades-relacionadas/publicacion-resolucion-fijacion-vnr-adaptado-2031'
SUP = W + '/empresas/electricidad/transmision/plan-inversiones'
DOC = W + '/seccion/centro_documental/electricidad/Documentos/Publicaciones/'


def _a(href, texto):
    return f'<a href="{href}">{texto}</a>'


def _sitio() -> dict[str, str]:
    menu = _a(ALTAS, 'Aprobación de las Altas y Bajas 2031') + _a(CICLO, 'Fijación del VNR Adaptado 2031')
    return {
        VAD: menu + _a(VAD + '/fijacion-vad-2030-2034-y-2031-2035', 'Fijación del VAD 2030-2034 y 2031-2035'),
        VAD + '/fijacion-vad-2030-2034-y-2031-2035': ''.join([
            menu,
            _a(W + '/Resoluciones/pdf/2030/Osinergmin-001-2030-OS-CD.pdf', '1.1 Resolución Osinergmin N° 001-2030-OS/CD'),
            _a(W2 + '/VAD-2030-2034/2.11 Empresa Norte.zip', '2.11 Empresa Norte'),
            _a(W2 + '/VAD-2030-2034/5.1%20Empresa%20Sur/Carta.zip', 'Carta'),
            _a(W2 + '/VAD-2030-2034/2.19 Empresa Sur.zip', '2.19 Recurso de reconsideración de Empresa Sur'),
            _a(W2 + '/VAD-2030-2034/4.6%20ST4%20Empresa%20Este.zip',
               '4.6 Sector Típico 4 - Empresa Este - S.E. Llano'),
            _a(W2 + '/VAD-2030-2034/3.4-Archivos-Calculo.rar', '3.4 Archivos de Cálculo de la Calificación'),
            _a(W2 + '/VAD-2030-2034/3.%20Publicaci%C3%B3n/Calculos_X.rar', 'Cálculos'),
            _a(W2 + '/VAD-2030-2034/1.2 Informe-Tecnico-054-2030-GRT.pdf', '1.2 Informe-Tecnico-054-2030-GRT'),
            _a('https://otro.invalid/VAD/2.12 Empresa Ajena.zip', '2.12 Empresa Ajena'),
            _a('http://www2.osinergmin.gob.pe/GRT/sin-cifrar.pdf', 'Sin cifrar'),
        ]),
        SST: menu + ''.join(_a(SST + '/' + h, h) for h in (
            'procedimiento-plan-inversiones-transmision-2029-2033', 'liquidacion-anual-sst-sct-2031',
            'peajes-comp-sistsec-comp-2029-2033')),
        SST + '/procedimiento-plan-inversiones-transmision-2029-2033': ''.join([
            _a(W2 + '/PIT-2029-2033/01%20Empresa%20Norte%20%28AD1-5%29.rar', '01 Empresa Norte (AD1-5)'),
            _a('https://www2.osinergmin.gob.pe/GRT/Fijacion-SST-SCT/PIT-2029-2033/E/09%20Empresa%20Oeste/Carta/c.pdf',
               'Carta'),
            _a(W + '/Resoluciones/pdf/2028/Osinergmin-050-2028-OS-CD.pdf', 'Resolución N° 050-2028-OS/CD'),
            _a(W2 + '/PIT-2029-2033/A/14-Empresa%20Norte/Norte-Archivo.rar', 'Norte-Archivo.rar'),
            _a(W2 + '/PIT-2029-2033/C/2-1-9-EmpresaSur.pptx', '2-1-9-EmpresaSur.pptx'),
            _a(W2 + '/PIT-2029-2033/D/190906-OFI-0855-Obs.pdf', '190906-OFI-0855-Obs.pdf'),
            _a(W2 + '/PIT-2029-2033/02-HojaInformativa-A-Publica.pdf', '02-HojaInformativa-A-Publica.pdf'),
        ]),
        SST + '/liquidacion-anual-sst-sct-2031': ''.join([
            _a(W + '/seccion/centro_documental/liq-2031/Cronograma.pdf', 'Cronograma'),
            _a(W + '/seccion/centro_documental/liq-2031/3.1%20Empresa%20de%20Generacion%20Uno%20S.A.zip',
               '3.1 Empresa de Generación Uno S.A.'),
        ]),
        ALTAS: _a(W2 + '/Aprobacion-Altas-Y-Bajas/2031/Empresa%20Norte.rar', 'Empresa Norte')
        + _a(W2 + '/Aprobacion-Altas-Y-Bajas/2031/Resolucion-070-2031.pdf', 'Resolución de altas y bajas'),
        VNR: _a(CICLO, 'Publicación de la Resolución de Fijación del VNR Adaptado 2031'),
        CICLO: '<table><tr><td>' + _a(W2 + '/VNR/VNRGIS/Empresa Norte.zip', 'Empresa Norte') + '</td></tr></table>'
        + _a(W + '/Resoluciones/pdf/2031/Osinergmin-090-2031-OS-CD.pdf', 'Resolución VNR 090-2031-OS/CD'),
        SUP: _a(DOC + 'Osinergmin-DSE-IT-PIT-2029-2033-2031-10.pdf', 'Supervisión de Cumplimiento del PIT'),
    }


class _Red:
    """El sitio simulado: sirve páginas, mide ficheros (cabeceras) y cuenta lo que se le pide."""

    def __init__(self, paginas, tamanos=None):
        self.paginas, self.tamanos, self.pedidas, self.medidas = paginas, tamanos or {}, [], []

    def leer(self, url):
        self.pedidas.append(url)
        if url not in self.paginas:
            raise OSError(f'404 {url}')
        return self.paginas[url]

    def medir(self, url):
        self.medidas.append(url)
        return self.tamanos.get(url, 1000)


INICIOS = {'vad': VAD, 'pit': SST, 'vnr': VNR, 'pit_supervision': SUP}


def _por_url(catalogo):
    return {p['url']: p for p in catalogo['publicados']}


def test_116_rf18_el_catalogo_sale_del_sitio_con_clase_empresa_y_periodo():
    """116:RF-18 — cada fichero publicado entra una vez con su clase, la empresa de su carpeta, de su rótulo numerado o
    de su recurso, y el periodo del proceso o del mes del informe; lo común del proceso va con la empresa «general». Un
    enlace de otro host o sin https no entra; una página índice que no es del PIT (peajes) no se pide."""
    red = _Red(_sitio())
    cat = cg.descubrir(red.leer, inicios=INICIOS, medir=red.medir)
    p = _por_url(cat)
    v = '/VAD-2030-2034/'
    assert p[W + '/Resoluciones/pdf/2030/Osinergmin-001-2030-OS-CD.pdf'] == {
        'url': W + '/Resoluciones/pdf/2030/Osinergmin-001-2030-OS-CD.pdf', 'clase': 'vad', 'empresa': 'general',
        'periodo': '2030-2034_2031-2035', 'nombre': 'Osinergmin-001-2030-OS-CD.pdf', 'tamano': 1000,
        'pagina': VAD + '/fijacion-vad-2030-2034-y-2031-2035', 'proceso': 'VAD_2030_2034_2031_2035'}
    assert p[W2 + v + '2.11 Empresa Norte.zip']['empresa'] == 'Empresa Norte'
    assert p[W2 + v + '5.1%20Empresa%20Sur/Carta.zip']['empresa'] == 'Empresa Sur'
    assert p[W2 + v + '2.19 Empresa Sur.zip']['empresa'] == 'Empresa Sur'
    assert p[W2 + v + '4.6%20ST4%20Empresa%20Este.zip']['empresa'] == 'Empresa Este'
    assert p[W2 + v + '3.4-Archivos-Calculo.rar']['empresa'] == 'general'
    # Una carpeta «3. Publicación» o un «Informe-Tecnico-…» numerado son documentos del proceso, no empresas (09-12).
    assert p[W2 + v + '3.%20Publicaci%C3%B3n/Calculos_X.rar']['empresa'] == 'general'
    assert p[W2 + v + '1.2 Informe-Tecnico-054-2030-GRT.pdf']['empresa'] == 'general'
    assert not any('otro.invalid' in u or u.startswith('http:') for u in p)
    pit = 'https://www2.osinergmin.gob.pe/GRT/Fijacion-SST-SCT/PIT-2029-2033/E/09%20Empresa%20Oeste/Carta/c.pdf'
    assert p[pit]['clase'] == 'pit_proceso' and p[pit]['empresa'] == 'Empresa Oeste' and p[pit]['periodo'] == '2029-2033'
    assert p[W2 + '/PIT-2029-2033/01%20Empresa%20Norte%20%28AD1-5%29.rar']['empresa'] == 'Empresa Norte'
    # El número unido por guiones («14-<empresa>», «2-1-9-<empresa>») también numera; una fecha de seis cifras no (09-12:
    # la propuesta inicial de una empresa del PIT 2021-2025 iba a «general»).
    assert p[W2 + '/PIT-2029-2033/A/14-Empresa%20Norte/Norte-Archivo.rar']['empresa'] == 'Empresa Norte'
    assert p[W2 + '/PIT-2029-2033/C/2-1-9-EmpresaSur.pptx']['empresa'] == 'Empresa Sur'  # el mismo nombre que en el VAD
    assert p[W2 + '/PIT-2029-2033/D/190906-OFI-0855-Obs.pdf']['empresa'] == 'general'
    assert p[W2 + '/PIT-2029-2033/02-HojaInformativa-A-Publica.pdf']['empresa'] == 'general'
    liq = W + '/seccion/centro_documental/liq-2031/3.1%20Empresa%20de%20Generacion%20Uno%20S.A.zip'
    assert (p[liq]['clase'], p[liq]['empresa'], p[liq]['periodo']) == ('pit_liquidacion', 'Empresa de Generacion Uno',
                                                                        '2031')
    alta = p[W2 + '/Aprobacion-Altas-Y-Bajas/2031/Empresa%20Norte.rar']
    assert (alta['clase'], alta['empresa'], alta['periodo']) == ('pit_liquidacion', 'Empresa Norte', '2031')
    paquete = p[W2 + '/VNR/VNRGIS/Empresa Norte.zip']
    assert (paquete['clase'], paquete['empresa'], paquete['periodo']) == ('vnr', 'Empresa Norte', '2031')
    assert p[W + '/Resoluciones/pdf/2031/Osinergmin-090-2031-OS-CD.pdf']['empresa'] == 'general'
    sup = p[DOC + 'Osinergmin-DSE-IT-PIT-2029-2033-2031-10.pdf']
    assert (sup['clase'], sup['empresa'], sup['periodo']) == ('pit_supervision', 'general', '2031-10')
    assert SST + '/peajes-comp-sistsec-comp-2029-2033' not in red.pedidas
    assert red.pedidas.count(ALTAS) == 1 and red.pedidas.count(CICLO) == 1
    # El catálogo lo acepta el corpus de la T7 tal cual: ninguna URL repetida y todas las clases conocidas.
    assert {x.clase for x in cr.leer_catalogo(cat)} == set(cr.CLASES) - {'sancion'}


def test_116_rf18_una_pagina_que_falla_no_oculta_las_demas_y_las_semillas_se_comprueban():
    """116:RF-18 — si una página no responde, se anota con su motivo y lo demás sigue. Las semillas (ficheros conocidos
    sin página que los enlace, como los informes de supervisión anteriores o las resoluciones de multas) entran solo si
    el sitio las confirma al medirlas, con el periodo de su nombre; una de otro host se rechaza sin pedirla."""
    sitio = _sitio()
    del sitio[SST + '/liquidacion-anual-sst-sct-2031']
    red = _Red(sitio, tamanos={DOC + 'Informe-PIT-dic2030.pdf': 5, DOC + 'retirado.pdf': None})
    semillas = [{'url': DOC + 'Informe-PIT-dic2030.pdf', 'clase': 'pit_supervision'},
                {'url': DOC + 'retirado.pdf', 'clase': 'sancion', 'periodo': '2014'},
                {'url': 'https://otro.invalid/multa.pdf', 'clase': 'sancion', 'periodo': '2020'},
                {'url': W + '/Resoluciones/pdf/2013/Osinergmin-198-2013-OS-CD.pdf', 'clase': 'sancion'}]
    cat = cg.descubrir(red.leer, inicios=INICIOS, medir=red.medir, semillas=semillas)
    p = _por_url(cat)
    assert p[DOC + 'Informe-PIT-dic2030.pdf']['periodo'] == '2030-12' and p[DOC + 'Informe-PIT-dic2030.pdf']['tamano'] == 5
    assert p[W + '/Resoluciones/pdf/2013/Osinergmin-198-2013-OS-CD.pdf'].items() >= {
        'clase': 'sancion', 'empresa': 'general', 'periodo': '2013'}.items()
    assert DOC + 'retirado.pdf' not in p and 'https://otro.invalid/multa.pdf' not in red.medidas
    motivos = {e['url']: e['motivo'] for e in cat['errores']}
    assert motivos[SST + '/liquidacion-anual-sst-sct-2031'].startswith('404')
    assert 'no responde' in motivos[DOC + 'retirado.pdf'] and 'host' in motivos['https://otro.invalid/multa.pdf']


def test_116_rf18_bajo_el_tope_primero_uno_por_clase_empresa_y_periodo():
    """116:RF-18 — con un tope de bytes, primero entra el fichero más pequeño de cada clase, empresa y periodo (así el
    resumen los lista todos), luego el resto de menor a mayor mientras quepa; lo que no cabe se cuenta aparte."""
    pub = [{'url': f'u{i}', 'clase': 'vad', 'empresa': e, 'periodo': '2030', 'tamano': t}
           for i, (e, t) in enumerate([('A', 50), ('A', 10), ('B', 70), ('B', 30), ('general', 5)])]
    elegidos, fuera = cg.priorizar(pub, tope=60)
    assert [x['url'] for x in elegidos] == ['u4', 'u1', 'u3'] and [x['url'] for x in fuera] == ['u0', 'u2']
    elegidos, fuera = cg.priorizar(pub, tope=10 ** 6, excluir=lambda x: x['tamano'] > 60)
    assert {x['url'] for x in fuera} == {'u2'} and len(elegidos) == 4


class _Respuesta:
    def __init__(self, codigo=200, location=None, cuerpo=b'<html></html>', cabeceras=None):
        self.status_code, self.content, self.url = codigo, cuerpo, ''
        self.headers = {**({'Location': location} if location else {}), **(cabeceras or {})}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise OSError(f'{self.status_code}')

    def close(self):
        pass


class _Http:
    def __init__(self, respuestas):
        self.respuestas, self.pedidas = list(respuestas), []

    def get(self, url, **kw):
        self.pedidas.append(url)
        return self.respuestas.pop(0)

    head = get


def test_116_rf18_el_transporte_solo_va_a_los_hosts_oficiales_y_mira_cada_salto(monkeypatch):
    """116:RF-18 — la lectura real pide solo a los hosts oficiales, con la salida ``corpus_regulatorio`` encendida (086:RF-22);
    una redirección a otra máquina se rechaza antes de pedirla, y el tamaño sale de la cabecera."""
    monkeypatch.setenv('CSG_SALIDA_CORPUS_REGULATORIO', '1')
    http = _Http([_Respuesta(302, 'https://otro.invalid/robo')])
    with pytest.raises(cg.CatalogoError, match='otra máquina'):
        cg.leer_pagina_oficial(VAD, http=http)
    assert http.pedidas == [VAD]
    with pytest.raises(cg.CatalogoError, match='host'):
        cg.leer_pagina_oficial('https://otro.invalid/x', http=_Http([]))
    http = _Http([_Respuesta(301, W2 + '/a.pdf'), _Respuesta(200, cabeceras={'Content-Length': '1234'})])
    assert cg.medir_oficial(W2 + '/b.pdf', http=http) == 1234 and http.pedidas == [W2 + '/b.pdf', W2 + '/a.pdf']
    assert cg.medir_oficial(W2 + '/c.pdf', http=_Http([_Respuesta(404)])) is None
    # El total sale de Content-Range del primer byte: el HEAD del servidor decía 20 bytes para todo (09-12).
    rango = _Respuesta(206, cabeceras={'Content-Range': 'bytes 0-0/98765', 'Content-Length': '1'})
    assert cg.medir_oficial(W2 + '/d.rar', http=_Http([rango])) == 98765
    monkeypatch.setenv('CSG_SALIDA_CORPUS_REGULATORIO', '0')
    http = _Http([])
    with pytest.raises(cg.CatalogoError):
        cg.leer_pagina_oficial(VAD, http=http)
    assert http.pedidas == []


def test_116_t7b_la_herramienta_descubre_y_resume_por_clase(tmp_path, monkeypatch, capsys):
    """116:RF-18 — ``tools/corpus_regulatorio.py --descubrir`` deja el catálogo; ``--resumen`` con ``--catalogo`` dice
    por clase qué empresas y periodos hay en el índice y cuáles del catálogo faltan."""
    from apoyo import cargar_herramienta

    red = _Red(_sitio())
    monkeypatch.setattr(cg, 'leer_pagina_oficial', red.leer)
    monkeypatch.setattr(cg, 'medir_oficial', red.medir)
    monkeypatch.setattr(cg, 'INICIOS', INICIOS)
    guion = cargar_herramienta('corpus_regulatorio.py', 'corpus_regulatorio_t7b')
    catalogo = tmp_path / 'catalogo.json'
    assert guion.main(['--descubrir', '--catalogo', str(catalogo), '--carpeta', str(tmp_path / 'c'),
                       '--pausa', '0']) == 0
    datos = json.loads(catalogo.read_text(encoding='utf-8'))
    assert len(datos['publicados']) == len(_por_url(datos)) >= 15
    capsys.readouterr()
    assert guion.main(['--carpeta', str(tmp_path / 'c'), '--catalogo', str(catalogo), '--resumen']) == 0
    res = json.loads(capsys.readouterr().out)
    assert res['ficheros'] == 0 and res['faltan']['vad']['Empresa Sur'] == ['2030-2034_2031-2035']
    assert res['faltan']['pit_supervision'] == {'general': ['2031-10']}


def test_116_rf18_cada_periodo_del_pit_y_su_modificacion_en_su_carpeta_por_empresa():
    """116:RF-18 — el proceso de cada fichero separa un periodo del PIT de su modificación; con las siglas locales, el
    fichero va a ``empresas/<SIGLA>/descargas/<PROCESO>/<host>/<ruta>`` (la forma de las descargas que ya hay), lo común a
    ``empresas/general``, y los informes de supervisión a ``supervision_pit``."""
    base = {'empresa': 'Empresa Norte', 'periodo': '2017-2021'}
    assert cg.proceso_de({**base, 'clase': 'pit_proceso', 'pagina': SST + '/ProcPInv2017_2021'}) == 'PIT_2017_2021'
    assert cg.proceso_de({**base, 'clase': 'pit_proceso', 'pagina': SST + '/modificacion-plan-inversiones-2017-2021'}) \
        == 'PIT_2017_2021_MODIFICACION'
    assert cg.proceso_de({**base, 'clase': 'pit_liquidacion', 'periodo': '2031', 'pagina': ALTAS}) == 'ALTAS_BAJAS_2031'
    siglas = cg.leer_siglas({'siglas': [{'alias': 'Empresa Norte|EN', 'sigla': 'ENOR'}]})
    pub = cr.leer_catalogo({'publicados': [
        {'url': W2 + '/PIT-2017/01%20Empresa%20Norte%20%28AD1%29.rar', 'empresa': 'Empresa Norte', 'periodo': '2017-2021',
         'clase': 'pit_proceso', 'proceso': 'PIT_2017_2021_MODIFICACION'},
        {'url': W + '/Resoluciones/pdf/2017/R-1.pdf', 'empresa': 'general', 'periodo': '2017-2021',
         'clase': 'pit_proceso', 'proceso': 'PIT_2017_2021'},
        {'url': DOC + 'Informe-PIT-dic2020.pdf', 'empresa': 'general', 'periodo': '2020-12', 'clase': 'pit_supervision'},
        {'url': W2 + '/x/Empresa%20Nueva%3F.zip', 'empresa': 'Empresa Nueva', 'periodo': '2017-2021',
         'clase': 'pit_proceso', 'proceso': 'PIT_2017_2021'}]})
    rutas = [cg.ruta_por_empresa(p, siglas) for p in pub]
    assert rutas == [
        ('empresas/ENOR/descargas/PIT_2017_2021_MODIFICACION/www2.osinergmin.gob.pe/GRT/Procesos-Regulatorios/PIT-2017/'
         '01 Empresa Norte (AD1).rar'),
        'empresas/general/descargas/PIT_2017_2021/www.osinergmin.gob.pe/Resoluciones/pdf/2017/R-1.pdf',
        'supervision_pit/Informe-PIT-dic2020.pdf',
        ('empresas/EMPRESA_NUEVA/descargas/PIT_2017_2021/www2.osinergmin.gob.pe/GRT/Procesos-Regulatorios/x/'
         'Empresa Nueva_.zip')]
    with pytest.raises(cg.CatalogoError, match='siglas'):
        cg.leer_siglas({'otra': []})


def test_116_t7b_la_descarga_por_empresa_no_pisa_lo_que_ya_esta_y_respeta_el_espacio(tmp_path, monkeypatch, capsys):
    """116:RF-18 — con ``--siglas`` la descarga va a las carpetas por empresa; un fichero que ya estaba en su ruta (lo
    bajó otro descargador) se adopta con su huella sin pedirlo ni pisarlo; ``--completo`` baja enteras esas clases y
    ``--libre-gb`` deja siempre 10 GB libres en el destino."""
    from apoyo import cargar_herramienta

    pub = [{'url': W2 + '/PIT/01%20Empresa%20Norte.rar', 'empresa': 'Empresa Norte', 'periodo': '2017-2021',
            'clase': 'pit_proceso', 'pagina': SST + '/ProcPInv2017_2021', 'tamano': 4},
           {'url': DOC + 'Informe-PIT-dic2020.pdf', 'empresa': 'general', 'periodo': '2020-12',
            'clase': 'pit_supervision', 'tamano': 3},
           {'url': W2 + '/VAD/grande.zip', 'empresa': 'general', 'periodo': '2030', 'clase': 'vad', 'pagina': VAD,
            'tamano': 2 ** 31}]
    catalogo, siglas = tmp_path / 'catalogo.json', tmp_path / 'siglas.json'
    catalogo.write_text(json.dumps({'publicados': pub}), encoding='utf-8')
    siglas.write_text(json.dumps({'siglas': [{'alias': 'Empresa Norte', 'sigla': 'ENOR'}]}), encoding='utf-8')
    carpeta = tmp_path / 'corpus'
    previo = carpeta / 'supervision_pit' / 'Informe-PIT-dic2020.pdf'
    previo.parent.mkdir(parents=True)
    previo.write_bytes(b'ya')
    pedidas = []

    def obtener(url, desde):
        pedidas.append(url)
        return 200, iter([b'RAR!'])
    monkeypatch.setattr(cg, 'obtener_oficial', obtener)
    guion = cargar_herramienta('corpus_regulatorio.py', 'corpus_regulatorio_t7b_drive')
    informe = tmp_path / 'informe.json'
    assert guion.main(['--catalogo', str(catalogo), '--carpeta', str(carpeta), '--siglas', str(siglas),
                       '--completo', 'pit_proceso,pit_supervision', '--libre-gb', '11', '--output-json',
                       str(informe)]) == 0
    assert pedidas == [W2 + '/PIT/01%20Empresa%20Norte.rar'] and previo.read_bytes() == b'ya'
    assert (carpeta / 'empresas/ENOR/descargas/PIT_2017_2021/www2.osinergmin.gob.pe/GRT/Procesos-Regulatorios/PIT/'
            '01 Empresa Norte.rar').read_bytes() == b'RAR!'
    r = json.loads(informe.read_text(encoding='utf-8'))
    assert r['adoptados'] == [DOC + 'Informe-PIT-dic2020.pdf'] and r['sin_bajar']['urls'] == [W2 + '/VAD/grande.zip']


def test_116_rf18_una_pagina_de_proceso_se_lee_sola_sin_recorrer_lo_demas():
    """116:RF-18 — con ``procesos`` se lee solo esa página de proceso (el PIT de un periodo, antes que lo demás) y sus
    ficheros entran con su clase y su proceso; ninguna página índice se pide."""
    red = _Red(_sitio())
    pagina = SST + '/procedimiento-plan-inversiones-transmision-2029-2033'
    cat = cg.descubrir(red.leer, inicios={}, procesos=[pagina])
    assert red.pedidas == [pagina] and len(cat['publicados']) == 7
    assert {(p['clase'], p['proceso']) for p in cat['publicados']} == {('pit_proceso', 'PIT_2029_2033')}

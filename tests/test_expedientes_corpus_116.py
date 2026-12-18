"""116 T12 a T14 y T16 a T18: los expedientes del corpus regulatorio, fichero por fichero, en el dataset con el que
aprenden MADRL, las familias y el RAG (116:RF-31 a RF-42). Las empresas, los expedientes y las cifras son inventados."""
import io
import json
import struct
import subprocess
import zipfile
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores import lector_corpus as lc
from convertersmartgrid.aplicacion import corpus_regulatorio as cr
from convertersmartgrid.aplicacion import dataset_regulatorio as dr
from convertersmartgrid.aplicacion import expedientes_corpus as ec

SAL = b'sal-de-prueba'
#: Empresas inventadas: una con su sigla en el nombre de un fichero común del proceso, otra con su carpeta, otra de prueba.
EMPA, EMPB, EMPZ = 'EMPA', 'EMPB', 'EMPZ'


# ------------------------------------------------------------------------------------------------ ficheros inventados
def _libro_pit(costo: float, *, codigo: str = 'ELE-001', kv: object = 60, nombre: str = 'LT Alfa Norte - Beta') -> bytes:
    """Un F-300_400 con su hoja F-305 de una alternativa: la cabecera del formato y dos elementos."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = 'F-305 Alt1'
    ws.append(['Base de datos de los elementos'])
    ws.append([None] * 10 + ['TOTAL'])
    ws.append(['Año', 'Titular', 'Código', 'Nombre', 'Instalación', 'Elemento', 'Módulo', 'kV', 'Nivel',
               'Longitud (km)', 'Costo'])
    ws.append([2042, 'Empresa Alfa', codigo, nombre, 'SET Alfa Norte', 'Linea', 'LT-060-SIM', kv, 'AT', 12.5, costo])
    ws.append([2043, 'Empresa Alfa', 'ELE-002', 'Transformador Beta', 'SET Beta', 'Transformador', 'TP-060-25',
               60, 'AT', None, 900000.0])
    hoja = wb.create_sheet('Notas')
    hoja.append(['Propuesta de Empresa Alfa para el periodo'])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _libro_cartera() -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = 'Inversiones'
    ws.append(['Código', 'Nombre del proyecto', 'Alimentador', 'Año', 'Costo total US$'])
    ws.append(['P-01', 'Nuevo alimentador', 'AL101', 2043, 150000.0])
    ws.append(['P-02', 'Banco de condensadores', 'AL102', 2044, 40000.0])
    ws.append(['Total', None, None, None, 190000.0])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _pdf(paginas: list[str]) -> bytes:
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    c = canvas.Canvas(b)
    for texto in paginas:
        c.drawString(72, 720, texto)
        c.showPage()
    c.save()
    return b.getvalue()


def _docx(texto: str) -> bytes:
    import docx
    d = docx.Document()
    d.add_paragraph(texto)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _zip(miembros: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in miembros.items():
            z.writestr(nombre, datos)
    return b.getvalue()


def _cifrado(datos: bytes) -> bytes:
    """El ZIP con la marca de cifrado en cada cabecera (bit 0 del general purpose flag), como el de un expediente con
    contraseña: zipfile no escribe ZIP cifrados."""
    b = bytearray(datos)
    for firma, desplazamiento in ((b'PK\x03\x04', 6), (b'PK\x01\x02', 8)):
        i = b.find(firma)
        while i != -1:
            flag = struct.unpack_from('<H', b, i + desplazamiento)[0] | 0x1
            struct.pack_into('<H', b, i + desplazamiento, flag)
            i = b.find(firma, i + 4)
    return bytes(b)


def _corpus(tmp: Path) -> Path:
    """Un corpus con índice: la propuesta y la modificación del PIT (la misma obra con otro costo), un comprimido con
    contraseña, uno dañado, uno sin formatos legibles, una entrada del índice que no está en disco, y los sueltos de un
    PIDE de otra empresa (cartera, informe en PDF, Word, un modelo de DIgSILENT y un cronograma)."""
    raiz = tmp / 'corpus'
    ficheros: dict[str, tuple[str, dict, bytes]] = {
        'https://regulador.invalid/pit/2041/CalculosEMPA.zip': (
            'empresas/general/descargas/PIT_2041_2045/regulador.invalid/CalculosEMPA.zip',
            {'empresa': 'general', 'periodo': '2041-2045', 'proceso': 'PIT_2041_2045', 'clase': 'pit_proceso'},
            _zip({'Propuesta/F-300_400.xlsx': _libro_pit(1_000_000.0),
                  'Propuesta/Informe sustentatorio.pdf': _pdf(['Informe de la propuesta de Empresa Alfa',
                                                                'Capitulo 2: diagnostico de la SET Alfa Norte']),
                  'Propuesta/anexos.zip': _zip({'Anexo 1 memoria.txt': 'Memoria descriptiva del plan'.encode()}),
                  'Propuesta/cronograma.mpp': b'\xd0\xcf\x11\xe0 proyecto'})),
        'https://regulador.invalid/pit/2041/mod/F300EMPA.zip': (
            'empresas/EMPA/descargas/PIT_2041_2045_MODIFICACION/regulador.invalid/F300EMPA.zip',
            {'empresa': EMPA, 'periodo': '2041-2045', 'proceso': 'PIT_2041_2045_MODIFICACION', 'clase': 'pit_proceso'},
            _zip({'F-300_400 modificado.xlsx': _libro_pit(1_200_000.0, kv='60 kV')})),
        'https://regulador.invalid/pit/2041/clave.zip': (
            'empresas/EMPA/descargas/PIT_2041_2045/regulador.invalid/clave.zip',
            {'empresa': EMPA, 'periodo': '2041-2045', 'proceso': 'PIT_2041_2045', 'clase': 'pit_proceso'},
            _cifrado(_zip({'secreto.xlsx': _libro_pit(1.0)}))),
        'https://regulador.invalid/pit/2041/roto.zip': (
            'empresas/EMPA/descargas/PIT_2041_2045/regulador.invalid/roto.zip',
            {'empresa': EMPA, 'periodo': '2041-2045', 'proceso': 'PIT_2041_2045', 'clase': 'pit_proceso'},
            b'PK\x03\x04 esto no es un zip'),
        'https://regulador.invalid/pit/2041/planos.zip': (
            'empresas/EMPZ/descargas/PIT_2041_2045/regulador.invalid/planos.zip',
            {'empresa': EMPZ, 'periodo': '2041-2045', 'proceso': 'PIT_2041_2045', 'clase': 'pit_proceso'},
            _zip({'unifilar.dwg': b'AC1032 plano'})),
    }
    indice = {'esquema': cr.ESQUEMA, 'ficheros': {}}
    for url, (rel, datos, contenido) in ficheros.items():
        destino = raiz / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(contenido)
        import hashlib
        indice['ficheros'][url] = {**datos, 'url': url, 'nombre': Path(rel).name, 'fichero': rel,
                                   'sha256': hashlib.sha256(contenido).hexdigest(), 'tamano': len(contenido),
                                   'fecha': '2041-01-01T00:00:00+00:00'}
    indice['ficheros']['https://regulador.invalid/pit/2041/perdido.pdf'] = {
        'empresa': EMPA, 'periodo': '2041-2045', 'proceso': 'PIT_2041_2045', 'clase': 'pit_proceso', 'nombre': 'p.pdf',
        'url': 'https://regulador.invalid/pit/2041/perdido.pdf', 'fichero': 'empresas/EMPA/descargas/perdido.pdf',
        'sha256': '0' * 64, 'tamano': 10, 'fecha': '2041-01-01T00:00:00+00:00'}
    sueltos = {'empresas/EMPB/PIDE_2042/Propuesta/Cartera de inversiones.xlsx': _libro_cartera(),
               'empresas/EMPB/PIDE_2042/Propuesta/Informe PIDE.pdf': _pdf(['Plan de inversiones de Empresa Beta']),
               'empresas/EMPB/PIDE_2042/Propuesta/Memoria.docx': _docx('Memoria del PIDE de Empresa Beta'),
               'empresas/EMPB/PIDE_2042/Propuesta/Modelo red.pfd': b'pfd binario',
               '_catalogo_regulador/siglas.json': json.dumps({'siglas': [{'alias': 'Empresa Alfa', 'sigla': EMPA}]})
               .encode()}
    for rel, contenido in sueltos.items():
        (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
        (raiz / rel).write_bytes(contenido)
    (raiz / cr.INDICE).write_text(json.dumps(indice, ensure_ascii=False), encoding='utf-8')
    return raiz


@pytest.fixture
def leido(tmp_path):
    corpus = _corpus(tmp_path)
    trabajo, temporal = tmp_path / 'trabajo', tmp_path / 'tmp'
    r = lc.extraer(corpus, trabajo, temporal=temporal, siglas=[EMPA, EMPB, EMPZ])
    lecturas, esperados = lc.cargar_lecturas(trabajo)
    return {'corpus': corpus, 'trabajo': trabajo, 'temporal': temporal, 'r': r, 'lecturas': lecturas,
            'esperados': esperados, 'por_ruta': {l['fuente']['ruta']: l for l in lecturas}}


def _lectura(leido, fin: str):
    return next(l for r, l in leido['por_ruta'].items() if r.endswith(fin))


#: La razón social de cada sigla (las siglas del corpus, 116:RF-28): con ella, su nombre en un texto pasa a seudónimo.
CANON = {'Empresa Alfa': EMPA, 'Empresa Beta': EMPB}


def _tablas(leido, prueba=(EMPZ,)):
    return ec.tablas_de_expedientes(leido['lecturas'], sal=SAL, canon=CANON, prueba=prueba)


# ------------------------------------------------------------------------------------------------------- T12
def test_116_rf31_cada_comprimido_con_su_entregable_empresa_y_periodo(leido):
    """116:RF-31 — cada comprimido se abre en una carpeta temporal fuera del corpus, que se borra al terminarlo; su
    entregable, periodo y etapa salen del índice, y la empresa de un fichero común, de la sigla de su nombre."""
    l = _lectura(leido, 'CalculosEMPA.zip')
    f = l['fuente']
    assert (f['empresa'], f['entregable'], f['periodo'], f['url']) == (
        EMPA, 'pit', '2041-2045', 'https://regulador.invalid/pit/2041/CalculosEMPA.zip')
    rutas = {r['ruta'].split('::', 1)[-1]: r for r in l['registros']}
    assert rutas['Propuesta/F-300_400.xlsx']['etapa'] == 'propuesta'
    assert rutas['Propuesta/F-300_400.xlsx']['estado'] == 'leido'
    assert _lectura(leido, 'F300EMPA.zip')['fuente']['etapa'] == 'modificacion'
    assert list(leido['temporal'].iterdir()) == []                         # nada queda en la carpeta temporal
    with pytest.raises(lc.LectorCorpusError, match='dentro del corpus'):
        lc.extraer(leido['corpus'], leido['corpus'] / 'trabajo')


def test_116_rf33_contrasena_danado_y_sin_formatos_con_su_direccion_y_causa(leido):
    """116:RF-33 — el comprimido con contraseña, el dañado y el que no trae ningún formato legible se dicen con su
    dirección de origen y su causa, y la extracción sigue con los demás."""
    causas = {p['url']: p['causa'] for p in leido['r']['problemas']}
    assert causas['https://regulador.invalid/pit/2041/clave.zip'] == 'con contraseña'
    assert causas['https://regulador.invalid/pit/2041/roto.zip'].startswith('dañado')
    assert causas['https://regulador.invalid/pit/2041/planos.zip'] == 'sin ningún formato legible dentro'
    assert len(leido['r']['leidos']) == len(leido['esperados'])


def test_116_rf33_rar_con_contrasena_por_la_herramienta(tmp_path):
    """116:RF-33 — un .rar se abre con 7-Zip o con el tar de Windows; si la herramienta dice que está cifrado, la causa
    es la contraseña (sin ella, «dañado o ilegible» con la última línea de su salida)."""
    rar = tmp_path / 'x.rar'
    rar.write_bytes(b'Rar!\x1a\x07\x00')

    def cifrado(orden, **kw):
        return subprocess.CompletedProcess(orden, 1, '', 'tar: Encrypted file is unsupported')

    def roto(orden, **kw):
        return subprocess.CompletedProcess(orden, 1, '', 'tar: Truncated input file')

    assert lc.abrir_con_herramienta(rar, tmp_path / 'a', ejecutar=cifrado)[1] == 'con contraseña'
    assert lc.abrir_con_herramienta(rar, tmp_path / 'b', ejecutar=roto)[1] == 'dañado o ilegible (tar: Truncated input file)'


def test_116_rf36_lo_leido_con_la_misma_huella_no_se_abre_otra_vez(leido):
    """116:RF-36 — una segunda corrida no abre nada; un fichero que cambia se lee otra vez, solo él; uno marcado como
    extraído en el índice y sin su lectura en la carpeta de trabajo se reabre y se dice."""
    r = lc.extraer(leido['corpus'], leido['trabajo'], temporal=leido['temporal'])
    assert r['leidos'] == [] and len(r['ya_leidos']) == len(leido['esperados'])
    docx = leido['corpus'] / 'empresas/EMPB/PIDE_2042/Propuesta/Memoria.docx'
    docx.write_bytes(_docx('Memoria corregida'))
    r = lc.extraer(leido['corpus'], leido['trabajo'], temporal=leido['temporal'])
    assert r['leidos'] == ['empresas/EMPB/PIDE_2042/Propuesta/Memoria.docx']
    lc.marcar(leido['corpus'], leido['lecturas'], 'h' * 64)
    otra = leido['trabajo'].parent / 'otro_trabajo'
    r = lc.extraer(leido['corpus'], otra, temporal=leido['temporal'], limite=1)
    assert len(r['reabiertos']) == 1 and len(r['pendientes']) == len(leido['esperados']) - 1


# ------------------------------------------------------------------------------------------------------- T16
def test_116_rf38_cada_fichero_y_cada_miembro_con_su_registro(leido):
    """116:RF-38 — cada fichero del índice, cada suelto y cada miembro de cada comprimido (también el comprimido dentro
    del comprimido) tiene su registro: leído, de referencia o no leído con su causa; la cobertura da el 100 %."""
    cob = ec.cobertura(leido['lecturas'], leido['esperados'])
    assert cob['porcentaje'] == 100.0 and cob['registrados'] == cob['ficheros']
    todos = {r['ruta']: r for l in leido['lecturas'] for r in l['registros']}
    anidado = next(k for k in todos if k.endswith('anexos.zip::Anexo 1 memoria.txt'))
    assert todos[anidado]['estado'] == 'leido'
    assert todos[next(k for k in todos if k.endswith('cronograma.mpp'))]['causa'].startswith('cronograma de MS Project')
    assert todos[next(k for k in todos if k.endswith('Modelo red.pfd'))]['estado'] == 'referencia'
    assert todos['empresas/EMPA/descargas/perdido.pdf']['causa'] == 'en el índice del corpus y no en disco'
    assert todos[next(k for k in todos if k.endswith('clave.zip::secreto.xlsx'))]['causa'] == 'con contraseña'
    assert all(r['estado'] in ec.ESTADOS and (r['estado'] != 'no_leido' or r['causa']) for r in todos.values())
    assert cob['por_estado']['no_leido'] >= 5


def test_116_rf38_un_fichero_sin_registro_detiene_la_construccion(leido):
    """116:RF-38 — un miembro listado sin registro, o un fichero del inventario sin lectura, detiene la construcción
    diciendo cuál."""
    lecturas = json.loads(json.dumps(leido['lecturas']))
    l = next(x for x in lecturas if x['fuente']['ruta'].endswith('CalculosEMPA.zip'))
    perdido = l['registros'].pop()['ruta']
    with pytest.raises(ec.ExpedientesError, match='sin registro'):
        ec.cobertura(lecturas, leido['esperados'])
    with pytest.raises(ec.ExpedientesError, match=perdido.split('::')[-1].replace('.', r'\.')):
        ec.cobertura(lecturas, leido['esperados'])
    with pytest.raises(ec.ExpedientesError, match='nuevo.pdf'):
        ec.cobertura(leido['lecturas'], [*leido['esperados'], 'empresas/EMPA/nuevo.pdf'])


# ------------------------------------------------------------------------------------------------- T13, T17
def test_116_rf32_rf39_una_fila_por_obra_enlazada_entre_etapas(leido):
    """116:RF-32, RF-39 — el F-305 de la propuesta y el de la modificación dan una sola fila por obra: la última etapa
    manda, con las etapas vistas y el costo de la primera; tipos y unidades normalizados ("60 kV" → 60, km, USD, año
    entero). La cartera del PIDE da sus obras por su lector."""
    t = _tablas(leido)
    pit = t['tablas']['obras_pit']
    assert len(pit) == 2 and t['repetidas'] == 2
    linea = next(o for o in pit if o['tipo'] == 'linea')
    assert linea['etapas'] == ['propuesta', 'modificacion'] and linea['etapa'] == 'modificacion'
    assert (linea['costo'], linea['costo_primera_etapa'], linea['moneda']) == (1_200_000.0, 1_000_000.0, 'USD')
    assert (linea['nivel_tension_kv'], linea['metrado'], linea['unidad'], linea['anio_entrada']) == (60.0, 12.5, 'km',
                                                                                                     2042)
    assert linea['modulo'] == 'LT-060-SIM' and linea['obra'].startswith('OBR_')
    pide = t['tablas']['obras_pide']
    assert sorted(o['costo'] for o in pide) == [40_000.0, 150_000.0]
    assert {o['tipo'] for o in pide} >= {'compensacion'}
    assert set(pit[0]) - {'particion'} == ec.CAMPOS_OBRA


def test_116_rf39_normalizacion_y_esquema():
    """116:RF-39 — la fila que no cumple el esquema se descarta con su motivo; lo normalizable se normaliza."""
    base = {'empresa': EMPA, 'entregable': 'pit', 'periodo': '2041-2045', 'codigo': 'X1'}
    fila, _ = ec.normalizar_obra({**base, 'kv': 22900, 'anio': '43', 'metrado': 1500, 'unidad': 'm',
                                  'costo': '1.234.567,5', 'moneda': 'S/'})
    assert (fila['nivel_tension_kv'], fila['anio_entrada'], fila['metrado'], fila['unidad']) == (22.9, 2043, 1.5, 'km')
    assert (fila['costo'], fila['moneda']) == (1234567.5, 'PEN')
    assert ec.normalizar_obra({**base, 'costo': -5, 'moneda': 'USD'})[1].startswith('costo negativo')
    assert ec.normalizar_obra({**base, 'costo': 5})[1] == 'costo sin moneda'
    assert ec.normalizar_obra({**base, 'anio': 1850})[1].startswith('año fuera de rango')
    assert ec.normalizar_obra({**base, 'entregable': 'otro'})[1].startswith('sin empresa')
    assert ec.normalizar_obra({**base, 'unidad': 'kg', 'metrado': 3})[1].startswith('unidad')


def test_116_rf39_informe_de_calidad(leido):
    """116:RF-39 — la cobertura por empresa, entregable, periodo y etapa, y los nulos de cada campo por tabla."""
    c = _tablas(leido)['calidad']
    assert {(x['entregable'], x['etapa']) for x in c['cobertura']['obras']} >= {('pit', 'modificacion'),
                                                                                ('pide', 'propuesta')}
    assert all(x['empresa'].startswith('EMP_') for k in c['cobertura'] for x in c['cobertura'][k])
    assert c['nulos_por_campo']['obras_pit']['estado_regulador'] == 2
    assert c['nulos_por_campo']['obras_pit']['costo'] == 0


# ------------------------------------------------------------------------------------------------------- T13, T18
def test_116_rf34_rf42_el_dataset_por_empresa_y_el_paquete_de_colab(leido, tmp_path):
    """116:RF-34, RF-42 — las tablas entran en el dataset partidas por empresa (la de prueba no sale a Colab), con
    seudónimo, una por entregable; el paquete de Colab las lleva con la huella del dataset; ningún nombre real sale."""
    exp = {**_tablas(leido), 'cobertura': ec.cobertura(leido['lecturas'], leido['esperados'])}
    dataset = dr.construir([], sal=SAL, prueba=[EMPZ], alias=CANON, expedientes=exp)
    assert dataset['resumen']['expedientes']['cobertura']['porcentaje'] == 100.0
    destino = tmp_path / 'datasets' / f'{dr.PREFIJO}20410101_000000'
    m = dr.escribir(dataset, destino)
    datos = dr.leer(destino)
    assert datos['obras_pit']['entrenamiento'] or datos['obras_pit']['validacion']
    colab = tmp_path / 'colab'
    mc = dr.copiar_para_colab(destino, colab)
    assert mc['origen_sha256'] == m['sha256']
    assert set(mc['resumen']['filas']) >= set(dr.TABLAS_EXPEDIENTES)
    salida = ''.join(p.read_text(encoding='utf-8') for p in colab.glob('*.jsonl'))
    for real in ('Empresa Alfa', 'Empresa Beta', 'Alfa Norte', EMPA, EMPB, 'regulador.invalid'):
        assert real not in salida
    z = dr.seudonimo(EMPZ, SAL)
    assert z not in salida                                                   # la de prueba se queda en el equipo
    assert dr.leer_de_colab(colab)['documentos']


def test_116_rf34_la_web_lleva_los_expedientes_en_el_paquete(leido, tmp_path, monkeypatch):
    """116:RF-34 — el paquete de Colab de cada familia (``_regulatorio_en``) lleva las tablas de los expedientes."""
    from convertersmartgrid.presentacion.web import entrenar_colab as ecw
    exp = {**_tablas(leido), 'cobertura': ec.cobertura(leido['lecturas'], leido['esperados'])}
    destino = tmp_path / 'datasets' / f'{dr.PREFIJO}20410101_000000'
    dr.escribir(dr.construir([], sal=SAL, prueba=[EMPZ], expedientes=exp), destino)
    monkeypatch.setenv(dr.VARIABLE, str(destino.parent))
    monkeypatch.delenv(dr.VARIABLE_FUENTES, raising=False)

    class Ctx:
        def log(self, _m):
            pass

    r = ecw._regulatorio_en(Ctx(), tmp_path / 'paquete' / 'regulatorio')
    assert r['incluido'] and r['filas']['obras_pit']['entrenamiento'] + r['filas']['obras_pit']['validacion'] == 2


def test_116_rf40_cada_fichero_como_documento_del_rag(leido):
    """116:RF-40 — cada página u hoja leída es un documento con su entregable, periodo, etapa y tipo, el texto con
    seudónimos; el corpus de conocimiento los toma como fuente opcional con la partición de su empresa."""
    from convertersmartgrid.aplicacion.asistente import corpus_conocimiento as cc
    docs = _tablas(leido)['tablas']['documentos']
    informe = [d for d in docs if 'diagnostico' in d['texto']]
    assert informe and informe[0]['entregable'] == 'pit' and informe[0]['etapa'] == 'propuesta'
    assert informe[0]['tipo_documento'] == 'informe' and informe[0]['parte'] == 2
    assert 'Alfa Norte' not in informe[0]['texto'] and 'INST_' in informe[0]['texto']
    assert any(d['entregable'] == 'pide' and d['tipo_documento'] == 'documento' for d in docs)    # el Word
    por_parte: dict[str, list] = {}
    for d in docs:
        por_parte.setdefault(d.pop('particion'), []).append(d)
    ejemplos = cc.ejemplos_de_documentos(por_parte)
    assert len(ejemplos) == len(docs) and 'expedientes_regulatorios' in cc.FUENTES_OPCIONALES
    assert {e['particion'] for e in ejemplos} <= set(dr.PARTICIONES) and all(e['uso'] == 'forma' for e in ejemplos)


def test_116_rf41_la_estructura_de_cada_expediente(leido):
    """116:RF-41 — qué trae cada expediente y en qué orden: el comprimido, su F-305, su informe y sus anexos, cada uno
    con su tipo, su formato y su número de páginas u hojas."""
    est = [e for e in _tablas(leido)['tablas']['estructuras'] if e['entregable'] == 'pit' and e['etapa'] == 'propuesta'
           and e['estado'] == 'leido']
    por_tipo = {e['tipo_documento']: e for e in est}
    assert por_tipo['formato']['formato'] == 'F-300' and por_tipo['formato']['partes'] == 2
    assert por_tipo['informe']['partes'] == 2
    ordenes = [e['orden'] for e in est if e['expediente'] == est[0]['expediente']]
    assert ordenes == sorted(ordenes)


# ------------------------------------------------------------------------------------------------------- T14
def test_116_rf35_el_indice_marca_lo_extraido_sin_borrar_nada(leido):
    """116:RF-35 — con el dataset verificado, cada fichero leído queda marcado en el índice con la huella del dataset
    (los sueltos, por su ruta); ningún fichero del corpus se borra."""
    antes = sorted(p.relative_to(leido['corpus']).as_posix() for p in leido['corpus'].rglob('*') if p.is_file())
    n = lc.marcar(leido['corpus'], leido['lecturas'], 'd' * 64)
    indice = cr.leer_indice(leido['corpus'])
    url = 'https://regulador.invalid/pit/2041/CalculosEMPA.zip'
    assert indice['ficheros'][url]['extraido']['dataset'] == 'd' * 64
    assert indice[cr.SUELTOS_EXTRAIDOS]['empresas/EMPB/PIDE_2042/Propuesta/Memoria.docx']['dataset'] == 'd' * 64
    assert 'extraido' not in indice['ficheros']['https://regulador.invalid/pit/2041/perdido.pdf']
    assert n == len(leido['lecturas']) - 1
    despues = sorted(p.relative_to(leido['corpus']).as_posix() for p in leido['corpus'].rglob('*') if p.is_file())
    assert antes == despues
    with pytest.raises(cr.CorpusError):
        cr.marcar_extraidos(leido['corpus'], [], '')


def test_116_rf37_el_dataset_sin_variable_de_entorno(tmp_path):
    """116:RF-37 — sin variables, el dataset se encuentra en la carpeta de fuentes normativas del perfil o en la de
    datos del conversor, y ``destino_nuevo`` escribe allí por defecto."""
    env = {'CSG_DATOS': str(tmp_path / 'datos')}
    destino = dr.destino_nuevo(env, perfil={})
    assert destino.parent == tmp_path / 'datos' / 'datasets' / 'regulatorio'
    dr.escribir(dr.construir([], sal=SAL), destino)
    assert dr.vigente(env, perfil={}) == destino
    fuentes = tmp_path / 'fuentes'
    otro = fuentes / f'{dr.PREFIJO}20990101_000000'
    dr.escribir(dr.construir([], sal=SAL), otro)
    assert dr.vigente({'CSG_DATOS': str(tmp_path / 'vacio')}, perfil={dr.CLAVE_PERFIL: str(fuentes)}) == otro
    assert dr.destino_nuevo(env, perfil={dr.CLAVE_PERFIL: str(fuentes)}).parent == fuentes


def test_116_rf57_un_lector_que_aborta_no_detiene_el_corpus():
    """116:RF-57 — el proceso de los libros que muere (como calamine al fallar una asignación de 18 GB) o que no
    termina en su plazo da ``LectorCaido``, y el siguiente libro se abre en un proceso nuevo."""
    import os
    import time
    try:
        with pytest.raises(lc.LectorCaido, match='terminó el proceso'):
            lc.en_proceso_aparte(os._exit, 3)
        assert lc.en_proceso_aparte(abs, -2) == 2
        with pytest.raises(lc.LectorCaido, match='no terminó en 2 s'):
            lc.en_proceso_aparte(time.sleep, 60, plazo_s=2)
        assert lc.en_proceso_aparte(abs, -5) == 5
    finally:
        lc.cerrar_aislamiento()


def test_116_rf58_la_pasada_con_ocr_reabre_solo_los_escaneados(leido):
    """116:RF-58 — un PDF escaneado leído sin OCR queda con su causa; la corrida con OCR reabre solo ese fichero (los
    demás siguen leídos) y lo deja leído con el texto del OCR."""
    rel = 'empresas/EMPB/PIDE_2042/Propuesta/Plano escaneado.pdf'
    (leido['corpus'] / rel).write_bytes(_pdf(['']))
    r = lc.extraer(leido['corpus'], leido['trabajo'], temporal=leido['temporal'])
    assert r['leidos'] == [rel]
    lecturas = {l['fuente']['ruta']: l for l in lc.cargar_lecturas(leido['trabajo'])[0]}
    assert lc.pide_ocr(lecturas[rel]) and not lc.pide_ocr(lecturas['empresas/EMPB/PIDE_2042/Propuesta/Informe PIDE.pdf'])
    r = lc.extraer(leido['corpus'], leido['trabajo'], temporal=leido['temporal'], ocr=lambda _p: ['texto del OCR'])
    assert r['leidos'] == [rel]
    lectura = {l['fuente']['ruta']: l for l in lc.cargar_lecturas(leido['trabajo'])[0]}[rel]
    assert not lc.pide_ocr(lectura) and lectura['registros'][0]['estado'] == 'leido'
    r = lc.extraer(leido['corpus'], leido['trabajo'], temporal=leido['temporal'], ocr=lambda _p: ['texto del OCR'])
    assert r['leidos'] == []


def test_116_rf59_las_huellas_se_guardan_mientras_avanza(tmp_path, monkeypatch):
    """116:RF-59 — las huellas calculadas quedan en disco durante la corrida, no solo al acabar: una corrida que muere
    sin pasar por su ``finally`` (un aborto nativo, una parada) no obliga a bajar otra vez todo el corpus."""
    corpus = _corpus(tmp_path)
    trabajo = tmp_path / 'trabajo'
    vistas = []
    original = lc.leer_fuente

    def mirando(*a, **k):
        guardadas = lc._cargar_json(trabajo / lc.HUELLAS, {})
        vistas.append(len(guardadas))
        return original(*a, **k)
    monkeypatch.setattr(lc, 'GUARDAR_HUELLAS_CADA', 1)
    monkeypatch.setattr(lc, 'leer_fuente', mirando)
    lc.extraer(corpus, trabajo, temporal=tmp_path / 'tmp', siglas=[EMPA, EMPB, EMPZ])
    assert vistas and vistas[0] >= 1 and vistas[-1] > vistas[0] and vistas == sorted(vistas)


def test_116_rf61_un_sustituto_suelto_no_tumba_la_corrida(tmp_path, monkeypatch):
    """116:RF-61 — un texto leído con un sustituto suelto (no se escribe en UTF-8) se guarda con «?» y la corrida sigue."""
    corpus = _corpus(tmp_path)
    trabajo = tmp_path / 'trabajo'
    original = lc.leer_fuente

    def con_sustituto(*a, **k):
        lectura = original(*a, **k)
        lectura['roto'] = 'texto \ude2f del pdf'
        return lectura
    monkeypatch.setattr(lc, 'leer_fuente', con_sustituto)
    out = lc.extraer(corpus, trabajo, temporal=tmp_path / 'tmp', siglas=[EMPA, EMPB, EMPZ])
    assert out['leidos'] and not out['pendientes']
    lecturas, _ = lc.cargar_lecturas(trabajo)
    assert lecturas and all(x['roto'] == 'texto ? del pdf' for x in lecturas)


def test_116_rf57_el_libro_caido_queda_no_leido_con_su_causa(tmp_path, monkeypatch):
    """116:RF-57 — un libro cuyo lector cae queda registrado como no leído con la causa, y el fichero siguiente se lee."""
    def cae(*_a, **_k):
        raise lc.LectorCaido('el lector nativo terminó el proceso al abrirlo')
    libro = tmp_path / 'roto.xlsx'
    libro.write_bytes(b'x')
    monkeypatch.setattr(lc, 'en_proceso_aparte', cae)
    r = lc.leer_fichero(libro, 'roto.xlsx', entregable='pit')
    assert r['estado'] == 'no_leido'
    assert 'LectorCaido' in r['causa'] and 'terminó el proceso' in r['causa']
    texto = tmp_path / 'nota.txt'
    texto.write_text('sigue', encoding='utf-8')
    assert lc.leer_fichero(texto, 'nota.txt', entregable='pit')['estado'] == 'leido'

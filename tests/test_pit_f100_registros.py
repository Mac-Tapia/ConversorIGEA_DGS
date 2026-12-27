"""Spec 107 (RF-228, RF-231 a RF-233): «Registros» del F-100 desde los medidores de cabecera, por barra de SET.

Sintéticas: una plantilla con la hoja «Registros» de cuatro SET inventadas (una barra con el medidor de su
transformador, una SET con dos barras de 10 kV, una barra sin medidor propio que es la suma de sus alimentadores y una
SET que no está en la estructura), el libro «medidor por alimentador» y el libro de cabecera con una hoja por medidor.
Real: la modificación 2025 del F-100 (``CSG_PIT_F100_MOD``) reconstruida desde la medición de 2025 de la carpeta de
demanda (``CSG_DEMANDA_DIR``), comparada columna a columna con lo que la empresa entregó.
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_periodo as f100  # noqa: E402
from convertersmartgrid.adaptadores.pit import f100_registros as reg  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402
from convertersmartgrid.dominio.estructura import estructura_de_dict  # noqa: E402

LECTURAS = 8
T0 = datetime(2025, 1, 1, 0, 15)

#: Las columnas de «Registros» de la plantilla: (letra, SET, barra, magnitud).
COLUMNAS = [('C', 'ALFA', 'Barra 10kV', 'kWh'), ('D', 'ALFA', 'Barra 10kV', 'kVARh'),
            ('E', 'BETA', 'Barra 10kV', 'kWh'), ('F', 'BETA', 'Barra 10kV', 'kWh'),
            ('G', 'GAMMA', 'Barra 22.9kV', 'kWh'), ('H', 'DELTA', 'Barra 10kV', 'kWh')]


def _kw(medidor: str, i: int) -> tuple[float, float]:
    """kW y kVAR del medidor en la lectura ``i``: los alimentadores de ALFA suman el 99 % de su barra."""
    barra = 100.0 + i
    return {'B-AA1T1': (barra, 10.0 + i), 'L-AA101': (0.6 * barra, 6.0), 'L-AA102': (0.39 * barra, 4.0),
            'B-BB1T1': (200.0 + i, 20.0), 'B-BB1T2': (300.0 + i, 30.0), 'L-BB101': (150.0, 15.0),
            'L-CC201': (40.0 + i, 4.0), 'L-CC202': (50.0 + i, 5.0)}[medidor]


def _plantilla(ruta: Path) -> Path:
    """La hoja «Registros» de 2024 con su índice, la fecha y hora, una columna por barra y magnitud y el total."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Registros'
    ws['B3'] = 'Fecha y Hora'
    for letra, st, barra, mag in COLUMNAS:
        ws[f'{letra}1'], ws[f'{letra}2'], ws[f'{letra}3'] = st, barra, mag
    for i in range(LECTURAS):
        r = 4 + i
        ws.cell(r, 1, i + 1)
        ws.cell(r, 2, datetime(2024, 1, 1, 0, 15) + timedelta(minutes=15 * i))
        for k, _c in enumerate(COLUMNAS):
            ws.cell(r, 3 + k, 999.0)                                  # el periodo anterior: nunca debe quedar
    fin = 3 + LECTURAS
    ws.cell(fin + 1, 3, f'=SUM(C4:C{fin})')
    wb.save(ruta)
    return ruta


def _medidores(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    h = wb.active
    h.title = 'alimentador_medidor'
    h.append(['codigo alimentador', 'Medidor', 'Nivel Tension', 'SET'])
    for fila in (['Barra', 'B-AA1T1', 10, 'AA'], ['AA101', 'L-AA101', 10, 'AA'], ['AA102', 'L-AA102', 10, 'AA'],
                 ['Barra', 'B-BB1T1', 10, 'BB'], ['Barra', 'B-BB1T2', 10, 'BB'], ['BB101', 'L-BB101', 10, 'BB'],
                 ['CC201', 'L-CC201', 22.9, 'CC'], ['CC202', 'L-CC202', 22.9, 'CC']):
        h.append(fila)
    wb.save(ruta)
    return ruta


def _cabecera(ruta: Path, *, sin: tuple[str, ...] = ()) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for m in ('B-AA1T1', 'L-AA101', 'L-AA102', 'B-BB1T1', 'B-BB1T2', 'L-BB101', 'L-CC201', 'L-CC202'):
        if m in sin:
            continue
        h = wb.create_sheet(m)
        h.append(['Fecha', 'kW tot', 'kVAR tot'])
        for i in range(LECTURAS):
            kw, kvar = _kw(m, i)
            h.append([T0 + timedelta(minutes=15 * i), kw, kvar])
    wb.save(ruta)
    return ruta


def _estructura():
    return estructura_de_dict({'zonales': [{'nombre': 'Z', 'sets': [
        {'codigo': 'SET 1', 'nombre': 'Alfa', 'siglas': ['AA'], 'alimentadores': ['AA101', 'AA102']},
        {'codigo': 'SET 2', 'nombre': 'Beta', 'siglas': ['BB'], 'alimentadores': ['BB101']},
        {'codigo': 'SET 3', 'nombre': 'Gamma', 'siglas': ['CC'], 'alimentadores': ['CC201', 'CC202']}]}]})


def _config() -> dict:
    return {'esquema': 'pit_f100_fuentes_v1',
            'fuentes': [{'clase': 'f100', 'rotulo': 'F-100 vigente', 'plantilla': True},
                        {'clase': 'medicion', 'rotulo': 'Medición', 'tambien': ['demanda']}],
            'reglas': [{'hojas': '^Registros$', 'clase': 'medicion'}],
            'productores': [{'hojas': '^Registros$', 'productor': 'registros'}], 'calcular': []}


def _espacio(tmp_path: Path, monkeypatch) -> tuple[Path, dict, dict]:
    from convertersmartgrid.aplicacion import fuentes_empresa as fe

    raiz = tmp_path / 'espacio'
    raiz.mkdir()
    config = _config()
    monkeypatch.setattr(f100, 'cargar_config', lambda ruta=None: config)
    fe.registrar(raiz, 'f100', _plantilla(tmp_path / 'F-100_AREA.xlsx'))
    fe.registrar(raiz, 'medicion', _cabecera(tmp_path / 'cabecera.xlsx'))
    medidores = _medidores(tmp_path / 'medidores.xlsx')
    e = _estructura()
    contexto = {'estructura': e, 'medidores': medidores, 'huella': f100.huella_de_contexto(medidores, e)}
    return raiz, config, contexto


def test_107_rf228_rf231_rf233_registros_por_barra_desde_los_medidores(tmp_path, monkeypatch):
    """107:RF-228/231/233 — cada barra con el medidor de su transformador (o la suma de sus alimentadores si no
    tiene), en energía del intervalo (kW × 0,25 h); las fechas del año base nuevo; lo que no se puede casar queda vacío
    con su motivo (nunca el valor del periodo anterior); el medidor se compara con la suma de sus alimentadores con la
    regla de balance de la calibración, y el informe queda junto al libro."""
    raiz, config, contexto = _espacio(tmp_path, monkeypatch)
    f100.guardar_ajustes(raiz, anio_base=2025, registros={'e': ['B-BB1T2']})
    est = f100.construir_en_espacio(raiz, config=config, contexto=contexto)
    assert est['anio_base'] == 2025 and est['libro']
    ws = openpyxl.load_workbook(raiz / f100.CARPETA / est['libro'])['Registros']
    assert [ws.cell(4 + i, 2).value for i in range(LECTURAS)] == [T0 + timedelta(minutes=15 * i)
                                                                 for i in range(LECTURAS)]
    for i in range(LECTURAS):
        r = 4 + i
        assert ws[f'C{r}'].value == pytest.approx(_kw('B-AA1T1', i)[0] * 0.25)          # medidor del transformador
        assert ws[f'D{r}'].value == pytest.approx(_kw('B-AA1T1', i)[1] * 0.25)          # su kVARh
        assert ws[f'E{r}'].value == pytest.approx(_kw('B-BB1T2', i)[0] * 0.25)          # declarada
        assert ws[f'F{r}'].value == pytest.approx(_kw('B-BB1T1', i)[0] * 0.25)          # deducida: la que queda
        assert ws[f'G{r}'].value == pytest.approx((_kw('L-CC201', i)[0] + _kw('L-CC202', i)[0]) * 0.25)
        assert ws[f'H{r}'].value is None                                                # SET fuera de la estructura
    assert ws['C12'].value == '=SUM(C4:C11)'                                            # la fórmula, intacta
    por_letra = {c['letra']: c for c in est['registros']}
    assert {k: por_letra[k]['origen'] for k in 'CDEFG'} == {'C': 'medidor', 'D': 'medidor', 'E': 'declarada',
                                                            'F': 'deducida', 'G': 'alimentadores'}
    assert por_letra['G']['alimentadores'] == ['CC201', 'CC202']
    assert 'no está en la estructura' in por_letra['H']['motivo']
    bal = por_letra['C']['balance']
    assert bal['alimentadores'] == ['AA101', 'AA102'] and bal['completo'] and bal['cuadra']
    assert bal['comparados'] == LECTURAS and bal['pct_dentro'] == 100.0 and '039:RF-27' in bal['regla']
    # Con dos barras de 10 kV no se sabe de cuál es cada alimentador: sin balance.
    assert not por_letra['E'].get('balance') and not por_letra['F'].get('balance')
    hoja = next(h for h in est['hojas'] if h['hoja'] == 'Registros')
    huecos = {x['columna']: x['motivo'] for x in hoja['huecos']}
    assert set(huecos) == {'H'} and 'DELTA' in huecos['H']
    informe = (raiz / f100.CARPETA / 'registros.json').read_text(encoding='utf-8')
    assert 'B-AA1T1' in informe and '"intervalo_min": 15.0' in informe
    assert f100.al_dia(raiz, config, contexto)
    # Otro libro de medidores u otra estructura cambian la huella: el libro deja de estar al día.
    otro = dict(contexto, huella=f100.huella_de_contexto(None, contexto['estructura']))
    assert not f100.al_dia(raiz, config, otro)


def test_107_rf232_dos_barras_de_la_misma_tension_se_declaran(tmp_path, monkeypatch):
    """107:RF-232 — una SET con dos barras de 10 kV: el formato no dice qué transformador es cada una; sin declaración
    las dos quedan vacías con los medidores candidatos en el motivo, y no se adivina. La declaración del operador es por
    letra de columna; una letra inválida se rechaza."""
    raiz, config, contexto = _espacio(tmp_path, monkeypatch)
    f100.guardar_ajustes(raiz, anio_base=2025)
    est = f100.construir_en_espacio(raiz, config=config, contexto=contexto)
    huecos = {x['columna']: x['motivo'] for h in est['hojas'] for x in h['huecos']}
    for letra in 'EF':
        assert 'declárelo' in huecos[letra] and 'B-BB1T1' in huecos[letra] and 'B-BB1T2' in huecos[letra]
    ws = openpyxl.load_workbook(raiz / f100.CARPETA / est['libro'])['Registros']
    assert all(ws[f'{c}{r}'].value is None for c in 'EF' for r in range(4, 4 + LECTURAS))
    assert ws['C4'].value == pytest.approx(25.0)                    # la otra SET no espera a la declaración
    with pytest.raises(f100.PitError):
        f100.guardar_ajustes(raiz, registros={'E4': ['B-BB1T1']})
    assert f100.leer_ajustes(raiz)['anio_base'] == 2025              # lo que no se pasa se conserva


def test_107_rf231_sin_medida_de_un_alimentador_no_se_escala(tmp_path, monkeypatch):
    """107:RF-231 — una barra sin medidor propio con un alimentador sin medida queda vacía con su motivo: no se escala
    la parte que sí hay. Sin estructura de la empresa, toda la hoja queda vacía con su motivo."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe

    raiz, config, contexto = _espacio(tmp_path, monkeypatch)
    fe.registrar(raiz, 'medicion', _cabecera(tmp_path / 'cab2.xlsx', sin=('L-CC202',)))
    f100.guardar_ajustes(raiz, anio_base=2025, registros={'F': ['B-BB1T1']})
    est = f100.construir_en_espacio(raiz, config=config, contexto=contexto)
    huecos = {x['columna']: x['motivo'] for h in est['hojas'] for x in h['huecos']}
    assert 'sin medida de CC202' in huecos['G'] and 'no se escala' in huecos['G']
    assert 'E' not in huecos and 'F' not in huecos                   # F declarada, E deducida
    sin = f100.construir_en_espacio(raiz, config=config, contexto={}, forzar=True)
    huecos = {x['columna']: x['motivo'] for h in sin['hojas'] for x in h['huecos']}
    assert set(huecos) == {'C', 'D', 'E', 'F', 'G', 'H'}
    assert all('estructura' in m for m in huecos.values())


def test_107_rf231_cabeceras_y_correspondencia():
    """107:RF-231 — la cabecera da la magnitud, la SET y la tensión de su barra; la SET se busca por nombre como
    palabras enteras (nunca por un trozo de otra palabra)."""
    assert reg.partir_cabecera('EL ALFA | Barra 22.9kV | kWh') == ('kw', 'EL ALFA', 'Barra 22.9kV', 22.9)
    assert reg.partir_cabecera('BETA | Barra 10kV | kVARh')[0] == 'kvar'
    e = _estructura()
    assert reg._set_de_cabecera(e, 'EL ALFA').codigo == 'SET 1'
    assert reg._set_de_cabecera(e, 'ALFAMAR') is None


def test_107_rf233_rutas_de_la_web_con_el_contexto_y_la_declaracion(monkeypatch):
    """107:RF-232/233 — la web guarda la declaración de «Registros» con el año base y pasa a la construcción la
    estructura y el libro de medidores del espacio; sin estructura, el contexto queda vacío y no falla."""
    import types

    from convertersmartgrid.presentacion.web import rutas_pit_f100 as rutas

    assert rutas.AjustesF100(registros={'AV': ['X']}).registros == {'AV': ['X']}
    ctx = rutas.contexto_del_espacio(types.SimpleNamespace(root='.', demanda={}))
    assert set(ctx) == {'estructura', 'medidores', 'libro_red', 'suministros', 'usuarios_perfil', 'tensiones_pfd',
                        'huella', 'source_crs'}
    # El CRS del espacio llega a la construcción y a su huella: sin él, el lector rechaza el bloque de cargas (107:RF-332).
    from convertersmartgrid.presentacion.web import services
    monkeypatch.setattr(services, 'crs_origen', lambda _ws: 'EPSG:32719')
    con = rutas.contexto_del_espacio(types.SimpleNamespace(root='.', demanda={}, options={}))
    assert ctx['source_crs'] == '' and con['source_crs'] == 'EPSG:32719' and con['huella'] != ctx['huella']
    assert ctx['tensiones_pfd'] is None                     # sin .pfd de referencia analizado (107:RF-235)
    assert ctx['medidores'] is None and ctx['suministros'] is None
    texto = Path(rutas.__file__).read_text(encoding='utf-8')
    assert 'contexto=contexto' in texto and 'contexto_del_espacio(ws)' in texto


# --- Real: la modificación 2025 reconstruida desde su medición --------------------------------------------------------

F100_MOD = os.environ.get('CSG_PIT_F100_MOD')
DEMANDA = os.environ.get('CSG_DEMANDA_DIR')
EVIDENCIA = os.environ.get('CSG_EVIDENCIA_F100')
#: La declaración del operador para las dos SET del área con dos barras de 10 kV en el formato (107:RF-232): qué
#: medidor de transformador va a cada columna. Es la que hizo la empresa en su entrega; el conversor no la adivina.
DECLARADAS = {'AV': ['TMB1T2'], 'AO': ['B-PN1T1']}


def _libro_de_medicion(anio: int) -> Path | None:
    """El libro de medición de cabecera del año, en la carpeta de demanda: el que trae las hojas de los medidores
    (reconocido por su contenido, ``tipo_de_libro``), dentro de la subcarpeta del año."""
    from convertersmartgrid.aplicacion import demanda_medida as dm
    for p in sorted(Path(DEMANDA).rglob('*.xls*')):
        if str(anio) in p.parent.name and dm.tipo_de_libro(p) == 'cabecera':
            return p
    return None


def _libro_de_medidores() -> Path | None:
    from convertersmartgrid.aplicacion import demanda_medida as dm
    return next((p for p in sorted(Path(DEMANDA).rglob('*.xls*')) if dm.tipo_de_libro(p) == 'medidores'), None)


def test_107_rf231_rf232_rf233_la_modificacion_2025_desde_su_medicion(tmp_path, perfil_real):
    """107:RF-231/232/233 — sobre el F-100 de la modificación 2025 como plantilla, con la medición de cabecera
    de 2025 y el libro de medidores de la empresa: cada columna que la empresa llenó desde un medidor (la barra con el
    medidor de su transformador, las dos barras de 10 kV declaradas y la barra sin medidor que es la suma de sus
    alimentadores) da, intervalo a intervalo, lo mismo que la entregada; las demás, huecos con su causa."""
    if not (F100_MOD and DEMANDA):
        pytest.skip('CSG_PIT_F100_MOD y CSG_DEMANDA_DIR: la modificación 2025 y la carpeta de demanda')
    from convertersmartgrid.aplicacion import demanda_medida as dm  # noqa: F401
    from convertersmartgrid.dominio.perfil_empresa import estructura_empresa

    medicion, medidores = _libro_de_medicion(2025), _libro_de_medidores()
    assert medicion is not None and medidores is not None, 'la carpeta de demanda no trae la medición 2025'
    plantilla = tmp_path / 'F-100_MOD.xlsx'
    shutil.copyfile(F100_MOD, plantilla)                             # los libros oficiales, solo en copia
    clas = fp.clasificar_libro(plantilla)
    h = clas.hoja('Registros')
    activo = tmp_path / 'perfil.json'
    activo.write_text(json.dumps({'perfil': perfil_real.nombre}), encoding='utf-8')
    estructura = estructura_empresa(activo)
    assert estructura is not None, f'el perfil {perfil_real.nombre} no trae estructura'
    # Las dos barras de 10 kV de dos SET: el formato no dice cuál es cada transformador; la empresa lo declara.
    _f, columnas = reg.columnas_de_registros(h)
    entorno = {'fuentes': {'medicion': medicion}, 'contexto': {'estructura': estructura, 'medidores': medidores},
               'ajustes': {'registros': DECLARADAS}, 'motivos': {}, 'informes': {}}
    wb = openpyxl.load_workbook(plantilla, keep_links=False)
    celdas, motivos = reg.registros(entorno)(wb, h, clas, 0)
    guardado = openpyxl.load_workbook(plantilla, read_only=True, data_only=True)['Registros']
    cache = {(r, c): v for r, fila in enumerate(guardado.iter_rows(values_only=True), start=1)
             for c, v in enumerate(fila, start=1)}
    informe = entorno['informes']['registros']
    lineas, iguales_todas = [], []
    for c in informe['columnas']:
        col = fp.numero(c['letra'])
        filas = h.celdas.get(col, [])
        entregadas = [(r, cache.get((r, col))) for r in filas if isinstance(cache.get((r, col)), (int, float))]
        if not entregadas:
            lineas.append(f"{c['letra']:>3} {c['cabecera']}: la entrega no la llena; "
                          f"{'escritas ' + str(c.get('escritas')) if c.get('escritas') else 'hueco: ' + c['motivo']}")
            continue
        # Con registro: se compara valor a valor. Sin registro (celda vacía o fila que falta en la medición) el
        # conversor deja el intervalo vacío y la entrega lo trae a 0: se cuenta aparte, nunca se rellena.
        con = [(r, v) for r, v in entregadas if celdas.get((r, col)) is not None]
        sin_registro = [v for r, v in entregadas if celdas.get((r, col)) is None]
        iguales = sum(1 for r, v in con if abs(celdas[(r, col)] - v) <= 1e-6 * max(1.0, abs(v)))
        origen = c.get('origen') or 'hueco'
        fuente = '+'.join(c.get('medidores') or c.get('alimentadores') or [])
        bal = c.get('balance') or {}
        extra = (f"; balance contra {'+'.join(bal['alimentadores'])}: {bal['pct_dentro']} % dentro de la holgura, "
                 f"{bal['por_encima']} por encima" if bal else '')
        if con:
            pct = 100.0 * iguales / len(con)
            ceros = sum(1 for v in sin_registro if v == 0)
            lineas.append(f"{c['letra']:>3} {c['cabecera']}: {origen} {fuente} — {iguales}/{len(con)} intervalos con "
                          f"registro iguales ({pct:.3f} %); {len(sin_registro)} sin registro en la medición, que la "
                          f"entrega pone a 0 ({ceros}) y el conversor deja vacíos{extra}")
            iguales_todas.append((c['letra'], pct, len(sin_registro) - ceros))
        else:
            lineas.append(f"{c['letra']:>3} {c['cabecera']}: hueco — la entrega la llena ({len(entregadas)} "
                          f"intervalos) desde un medidor que no trae la medición 2025: {c['motivo']}")
    if EVIDENCIA:
        Path(EVIDENCIA).write_text('\n'.join([
            'F-100 · «Registros» de la modificación 2025 reconstruida desde la medición de cabecera de 2025',
            f'medición: {medicion.name}; medidores: {medidores.name}; intervalo {informe["intervalo_min"]} min, '
            f'{informe["intervalos"]} intervalos', ''] + lineas) + '\n', encoding='utf-8')
    # Las cuatro barras que la empresa llenó desde un medidor o desde sus alimentadores, al 100 %.
    assert {x[0] for x in iguales_todas} >= {'Z', 'AO', 'AV', 'BB'}, lineas
    assert all(p == 100.0 and no_cero == 0 for _l, p, no_cero in iguales_todas), lineas


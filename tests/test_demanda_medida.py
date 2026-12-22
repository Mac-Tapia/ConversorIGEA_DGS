"""Spec 004, demanda medida: lectura de los cuatro libros sin datos reales.

Los libros se escriben aquí con openpyxl (``.xlsx``); el lector es el mismo para ``.xls``
y ``.xlsb`` (python-calamine). Las columnas se sortean de orden, como en la medición
real, donde cada medidor las exporta en otro orden. Con ``CSG_DEMANDA_DIR`` (la carpeta
con las cuatro subcarpetas de la distribuidora) corren además las de datos reales; los
valores no se imprimen: son datos de la distribuidora (P9).
"""
from __future__ import annotations

import os
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip('python_calamine')
openpyxl = pytest.importorskip('openpyxl')

from apoyo import codigo_real  # noqa: E402
from convertersmartgrid.aplicacion import demanda_medida as dm  # noqa: E402

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))
INICIO = datetime(2026, 7, 1)


def _libro(path: Path, hojas: dict[str, list[list]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for nombre, filas in hojas.items():
        hoja = wb.create_sheet(nombre)
        for fila in filas:
            hoja.append(fila)
    wb.save(path)
    return path


def _medicion(rng, n: int, columnas: dict[str, str], pico: int | None = None,
              vacios: float = 0.0, inicio: datetime = INICIO) -> tuple[list[list], dict]:
    """Hoja de medición con columnas en orden sorteado. Devuelve las filas y la máxima esperada.

    004:RF-112: la máxima es la de una hora seguida, así que el pico es una hora entera de 5 000 kW (los 4 registros
    que terminan en ``pico``, o los 4 primeros si ``pico`` < 3), con los mismos kVAR, kVA y FP: su media es ese registro.
    """
    nombres = list(columnas.values())
    rng.shuffle(nombres)
    cab = ['Local Time', 'Timestamp'] + nombres
    filas = [cab]
    pico = rng.randrange(n) if pico is None else pico
    pico = min(max(pico, 3), n - 1)
    hora = set(range(pico - 3, pico + 1))
    kvar_pico = round(5000.0 * rng.uniform(-0.3, 0.5), 1)
    esperado = {}
    for i in range(n):
        kw = 5000.0 if i in hora else round(rng.uniform(100, 4000), 1)
        kvar = kvar_pico if i in hora else round(kw * rng.uniform(-0.3, 0.5), 1)
        kva = (kw ** 2 + kvar ** 2) ** 0.5
        valores = {'kw': kw, 'kvar': kvar, 'kva': kva, 'fp_pct': 100 * kw / kva}
        fila = {columnas.get('kw'): kw, columnas.get('kvar'): kvar, columnas.get('kva'): kva,
                columnas.get('fp'): valores['fp_pct']}
        if i not in hora and rng.random() < vacios:
            fila[columnas['kw']] = None if rng.random() < 0.5 else 'n/d'
        t = inicio + timedelta(minutes=15 * i)
        filas.append([t, t] + [fila.get(c) for c in nombres])
        if i == pico:
            esperado = {'fecha': t, **valores}
    return filas, esperado


# =========================================================================== medidores
def test_medidores_del_alimentador(tmp_path):
    """004:RF-22 — el alimentador escrito devuelve cada medidor que le asigna el libro."""
    libro = _libro(tmp_path / 'm.xlsx', {'alimentador_medidor': [
        [None, None, None],
        ['codigo alimentador', 'Medidor', 'Nivel Tension'],
        ['A101', 'M-AB1', 10], ['a 101', 'M-AB2', 10], ['A102', 'M-XY9', 22.9], ['A101', 'M-AB1', 10],
    ]})
    meds = dm.leer_medidores(libro)
    assert dm.medidores_de(meds, 'A101') == ['M-AB1', 'M-AB2']
    assert dm.medidores_de(meds, 'A102') == ['M-XY9']


def test_celda_con_dos_medidores_se_parte(tmp_path):
    """004:RF-22 — «A Y B» en la celda del medidor son dos medidores, como en el libro real."""
    libro = _libro(tmp_path / 'm.xlsx', {'h': [['Alimentador', 'Medidor'], ['A1', 'IN1_V18 Y IN1_V119'],
                                               ['A2', 'M1, M2']]})
    meds = dm.leer_medidores(libro)
    assert dm.medidores_de(meds, 'A1') == ['IN1_V18', 'IN1_V119']
    assert dm.medidores_de(meds, 'A2') == ['M1', 'M2']


def test_hojas_completas_con_sufijo(tmp_path):
    """004:RF-24 / RF-32 — sin hoja con su nombre: la única hoja completa con su código se
    usa con aviso; si hay varias, se pide escribir la que se quiere y esa casa."""
    rng = random.Random(SEMILLA)
    pe, esperado = _medicion(rng, 20, {'kw': 'kW tot', 'kvar': 'kVAR tot'})
    tm, _ = _medicion(rng, 20, {'kw': 'kW tot', 'kvar': 'kVAR tot'})
    _libro(tmp_path / 'uno.xlsx', {'L-1_PE': pe})
    res = dm.maximas([tmp_path / 'uno.xlsx'], [('', 'L-1')])[0]
    assert res.kw == esperado['kw'] and res.avisos
    _libro(tmp_path / 'dos.xlsx', {'L-1_PE': pe, 'L-1_TM': tm})
    res = dm.maximas([tmp_path / 'dos.xlsx'], [('', 'L-1')])[0]
    assert 'L-1_PE' in res.error and 'L-1_TM' in res.error
    assert dm.maximas([tmp_path / 'dos.xlsx'], [('', 'L-1_PE')])[0].kw == esperado['kw']


def test_alimentador_sin_medidor_devuelve_vacio(tmp_path):
    """004:RF-23 — un alimentador que no está no inventa medidores: la web pide escribirlo."""
    libro = _libro(tmp_path / 'm.xlsx', {'h': [['Alimentador', 'Medidor'], ['A1', 'M1']]})
    assert dm.medidores_de(dm.leer_medidores(libro), 'NO_ESTA') == []


# =========================================================================== cabecera
def test_hoja_del_medidor_por_codigo_normalizado(tmp_path):
    """004:RF-24 — la hoja se busca en todos los libros, sin mayúsculas, espacios ni separadores."""
    rng = random.Random(SEMILLA)
    filas, esperado = _medicion(rng, 50, {'kw': 'kW tot', 'kvar': 'kVAR tot', 'kva': 'kVA tot'})
    _libro(tmp_path / 'SISTEMA A.xlsx', {'Otro-1': filas})
    _libro(tmp_path / 'SISTEMA B.xlsx', {'Info': [['x']], 'm ab_12': filas})
    res = dm.maximas([tmp_path], [('A1', 'M-AB12')])[0]
    assert res.error is None, res
    assert (res.libro, res.hojas) == ('SISTEMA B.xlsx', ['m ab_12'])
    assert res.kw == esperado['kw']


def test_prefijo_no_confunde_x1_con_x10(tmp_path):
    """004:RF-24 — ``X1`` no encuentra la hoja ``X10``: el sufijo va tras un separador."""
    rng = random.Random(SEMILLA)
    filas, _ = _medicion(rng, 10, {'kw': 'kW tot'})
    _libro(tmp_path / 'c.xlsx', {'X10': filas})
    assert dm.maximas([tmp_path / 'c.xlsx'], [('', 'X1')])[0].error


def test_medidor_partido_en_hojas_se_une_por_fecha(tmp_path):
    """004:RF-25 — una hoja por magnitud (``<medidor>_<sufijo>``) se une por fecha y hora."""
    rng = random.Random(SEMILLA)
    completo, esperado = _medicion(rng, 80, {'kw': 'kW tot', 'kvar': 'kVAR tot', 'kva': 'kVA tot'})
    cab = completo[0]
    partes = {}
    for suf, col in (('v19', 'kW tot'), ('v20', 'kVAR tot'), ('v9', 'kVA tot')):
        k = cab.index(col)
        filas = [[r[0], r[1], r[k]] for r in completo]
        cuerpo = filas[1:]
        rng.shuffle(cuerpo)                         # cada hoja en su propio orden
        partes[f'M7_{suf}'] = [filas[0]] + cuerpo
    _libro(tmp_path / 'c.xlsx', {**partes, 'M70': completo})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M7')])[0]
    assert res.error is None, res
    assert sorted(res.hojas) == ['M7_v19', 'M7_v20', 'M7_v9']
    assert res.fecha == esperado['fecha'].isoformat(sep=' ')
    assert (res.kw, res.kvar) == pytest.approx((esperado['kw'], esperado['kvar']))
    assert res.kva == pytest.approx(esperado['kva'])


def test_la_maxima_a_medianoche_conserva_su_hora(tmp_path):
    """004:RF-25, RF-28 — python-calamine lee el registro de las 00:00 como fecha sin hora
    (``date``) y los demás con hora: la máxima a medianoche salía «2026-07-01» y, partida
    en hojas, no casaba con la misma fecha y hora de las otras. Con las semillas 116, 183,
    299 y 309 la prueba sorteada caía justo ahí y fallaba solo a veces."""
    rng = random.Random(SEMILLA)
    # 004:RF-112: la hora sostenida que termina a medianoche (23:15 a 00:00).
    completo, esperado = _medicion(rng, 40, {'kw': 'kW tot', 'kvar': 'kVAR tot', 'kva': 'kVA tot'},
                                   pico=3, inicio=INICIO - timedelta(minutes=45))
    assert esperado['fecha'] == INICIO
    cab = completo[0]
    partes = {}
    for suf, col in (('v19', 'kW tot'), ('v20', 'kVAR tot'), ('v9', 'kVA tot')):
        k = cab.index(col)
        partes[f'M7_{suf}'] = [[r[0], r[1], r[k]] for r in completo]
    _libro(tmp_path / 'c.xlsx', {'M8': completo, **partes})
    for medidor in ('M8', 'M7'):
        res = dm.maximas([tmp_path / 'c.xlsx'], [('', medidor)])[0]
        assert res.error is None, res
        assert res.fecha == '2026-07-01 00:00:00', medidor
        assert (res.kw, res.kvar) == pytest.approx((esperado['kw'], esperado['kvar']))


def test_hoja_con_su_nombre_sin_kw_usa_sus_partes(tmp_path):
    """004:RF-25 — como en Ica: la hoja del medidor trae otras magnitudes y el kW está en
    una parte ``<medidor>_<sufijo>``."""
    rng = random.Random(SEMILLA)
    completo, esperado = _medicion(rng, 30, {'kw': 'kW tot', 'kvar': 'kVAR tot'})
    k_kw, k_kvar = completo[0].index('kW tot'), completo[0].index('kVAR tot')
    hojas = {
        'M5': [[r[0], r[1], r[k_kvar] if i else 'I a'] for i, r in enumerate(completo)],
        'M5_v19': [[r[0], r[1], r[k_kw]] for r in completo],
        'M5_v20': [[r[0], r[1], r[k_kvar]] for r in completo],
    }
    _libro(tmp_path / 'c.xlsx', hojas)
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M5')])[0]
    assert res.error is None, res
    assert sorted(res.hojas) == ['M5_v19', 'M5_v20']
    assert (res.kw, res.kvar) == pytest.approx((esperado['kw'], esperado['kvar']))
    assert res.columnas['fp'] == 'calculado con kW y kVA'


def _canales(rng, base: str, n: int = 60) -> tuple[dict[str, list[list]], dict]:
    """Medidor partido en canales como IN191 de Ica: kW, kVAR, kVA y una corriente, cada
    uno en su hoja ``<base>_V<n>`` y en su propio orden."""
    completo, esperado = _medicion(rng, n, {'kw': 'kW tot', 'kvar': 'kVAR tot', 'kva': 'kVA tot'})
    cab = completo[0]
    hojas = {}
    for canal, col in (('V18', 'kW tot'), ('V19', 'kVAR tot'), ('V20', 'kVA tot'), ('V9', None)):
        k = cab.index(col) if col else None
        filas = [[r[0], r[1], (r[k] if k is not None else 1.0)] for r in completo[1:]]
        rng.shuffle(filas)
        hojas[f'{base}_{canal}'] = [['Local Time', 'Timestamp', col or 'I a']] + filas
    return hojas, esperado


def test_canal_del_kw_toma_el_kvar_de_su_hoja_hermana(tmp_path):
    """004:RF-44 — ``IN1_V18`` solo trae kW: el kVAR y el kVA salen de ``IN1_V19`` e
    ``IN1_V20`` en la fecha del kW máximo, no de sus propios máximos."""
    rng = random.Random(SEMILLA)
    hojas, esperado = _canales(rng, 'IN1')
    otro, _ = _canales(rng, 'IN10')                 # IN10_V19 no es hermana de IN1_V18
    _libro(tmp_path / 'c.xlsx', {**hojas, **otro})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('A1', 'IN1_V18')])[0]
    assert res.error is None, res
    assert sorted(res.hojas) == ['IN1_V18', 'IN1_V19', 'IN1_V20']
    assert res.fecha == esperado['fecha'].isoformat(sep=' ')
    assert (res.kw, res.kvar) == pytest.approx((esperado['kw'], esperado['kvar']))
    assert res.kva == pytest.approx(esperado['kva']) and not res.kva_calculado
    assert res.fp_calculado and res.avisos


def test_kvar_en_dos_hojas_hermanas_no_se_elige(tmp_path):
    """004:RF-44 — si dos hojas dan el kVAR, no se toma ninguna y se avisa."""
    rng = random.Random(SEMILLA)
    hojas, esperado = _canales(rng, 'IN1')
    hojas['IN1_V29'] = hojas['IN1_V19']
    _libro(tmp_path / 'c.xlsx', hojas)
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'IN1_V18')])[0]
    assert res.kw == esperado['kw'] and res.kvar is None
    assert any('IN1_V29' in a for a in res.avisos)


def test_base_del_medidor_necesita_un_digito():
    """004:RF-44 — ``L-6613`` no tiene por base ``L``: juntaría medidores distintos."""
    assert dm.base_del_medidor('IN191_V18') == 'IN191'
    assert dm.base_del_medidor('L-6613_PE') == 'L-6613'
    assert dm.base_del_medidor('L-6613') is None
    assert dm.base_del_medidor('M7') is None


def test_canal_sin_hoja_se_une_al_medidor_que_ya_lo_da(tmp_path):
    """004:RF-45 — «IN1_V18 Y IN1_V119»: V119 no tiene hoja y es canal de IN1; sale una
    sola fila, con aviso, en cualquier orden. Pedido solo, se lee como IN1."""
    rng = random.Random(SEMILLA)
    hojas, esperado = _canales(rng, 'IN1')
    _libro(tmp_path / 'c.xlsx', hojas)
    for orden in (['IN1_V18', 'IN1_V119'], ['IN1_V119', 'IN1_V18']):
        res = dm.maximas([tmp_path / 'c.xlsx'], [('A1', m) for m in orden])
        assert [r.medidor for r in res] == ['IN1_V18'], res
        assert res[0].kvar == pytest.approx(esperado['kvar'])
        assert any('IN1_V119' in a for a in res[0].avisos)
    solo = dm.maximas([tmp_path / 'c.xlsx'], [('A1', 'IN1_V119')])[0]
    assert solo.error is None and solo.canal_de == 'IN1'
    assert (solo.kw, solo.kvar) == pytest.approx((esperado['kw'], esperado['kvar']))
    # Un canal de un medidor que no está sigue siendo un error (RF-32).
    assert dm.maximas([tmp_path / 'c.xlsx'], [('A1', 'IN9_V119')])[0].error


@pytest.mark.parametrize('variante', [
    {'kw': 'kW tot', 'kvar': 'kVAR tot', 'kva': 'kVA tot', 'fp': 'PF lag mean'},
    {'kw': 'kW tot mean', 'kvar': 'kVAR tot mean', 'kva': 'kVA tot mean', 'fp': 'PF lead mean'},
    {'kw': 'KW_TOT', 'kvar': 'kvar tot', 'kva': 'Pot Aparente', 'fp': 'Factor de Potencia'},
])
def test_columnas_por_nombre_en_cualquier_posicion(tmp_path, variante):
    """004:RF-26 — cada variante de nombre y cualquier orden de columnas."""
    rng = random.Random(SEMILLA)
    filas, esperado = _medicion(rng, 60, variante)
    _libro(tmp_path / 'c.xlsx', {'MED1': filas})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'MED1')])[0]
    assert res.error is None, res
    assert set(res.columnas) == {'kw', 'kvar', 'kva', 'fp'}
    assert res.kw == esperado['kw'], f'semilla {SEMILLA}'


def test_kw_maximo_con_su_fecha_y_el_resto_del_mismo_registro(tmp_path):
    """004:RF-27 / RF-28 — kW máximo y su fecha; kVAR, kVA y FP del mismo registro.

    Los demás registros tienen kVAR y kVA mayores que los del pico en muchos casos: si
    el lector buscara el máximo de cada columna, la prueba fallaría.
    """
    filas = [['kVA tot', 'Local Time', 'kW tot', 'PF lag mean', 'kVAR tot']]
    for i in range(30):
        t = INICIO + timedelta(minutes=15 * i)
        if 14 <= i <= 17:                 # 004:RF-112: una hora seguida, la que termina en el registro 17
            filas.append([1000.0, t, 900.0, 90.0, 436.0])
        else:
            filas.append([5000.0, t, 100.0 + i, 50.0, 4000.0])
    _libro(tmp_path / 'c.xlsx', {'M1': filas})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    assert res.fecha == (INICIO + timedelta(minutes=15 * 17)).isoformat(sep=' ')
    assert (res.kw, res.kvar, res.kva) == (900.0, 436.0, 1000.0)
    assert res.fp == pytest.approx(0.90)
    assert not res.kva_calculado and not res.fp_calculado


def test_fp_en_porcentaje_pasa_a_decimal_con_su_signo():
    """004:RF-28 — ``PF lag/lead mean`` vienen en %: se dan en tanto por uno, con su signo."""
    assert dm.fp_decimal(98.5) == pytest.approx(0.985)
    assert dm.fp_decimal(-97.0) == pytest.approx(-0.97)
    assert dm.fp_decimal(0.93) == 0.93
    assert dm.fp_decimal(-0.93) == -0.93
    assert dm.fp_decimal(355.0) is None, 'más de ±100 no es un FP: se calcula'


def test_varios_medidores_por_separado_sin_sumar(tmp_path):
    """004:RF-29 — un alimentador con varios medidores: un resultado por medidor."""
    rng = random.Random(SEMILLA)
    hojas, esperados = {}, {}
    for m in ('MA', 'MB', 'MC'):
        hojas[m], esperados[m] = _medicion(rng, 40, {'kw': 'kW tot', 'kvar': 'kVAR tot'})
    _libro(tmp_path / 'c.xlsx', hojas)
    res = dm.maximas([tmp_path / 'c.xlsx'], [('A1', m) for m in hojas])
    assert [r.medidor for r in res] == ['MA', 'MB', 'MC']
    assert [r.kw for r in res] == [esperados[m]['kw'] for m in hojas]
    assert all(r.alimentador == 'A1' for r in res)


def test_reactiva_del_registro_de_la_pot_del_cliente(tmp_path):
    """004:RF-66 — «maestro_lib» lleva a la hoja de 15 minutos de cada cliente; su kVAR es
    el ERI × 4 del registro en que dio su POT; sin hoja, sigue con su ERI/EA del mes."""
    from convertersmartgrid.dominio.ajuste_cabecera import Objetivo, fijas_de

    rng = random.Random(SEMILLA)
    pico = rng.randint(1, 20)
    hoja = [['CLIENTE / GRUPO', '700'], [], ['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'POT']]
    for k in range(24):
        ea = 100.0 if k == pico else 10.0 + k
        hoja.append(['700', '01/07/2026', f'{k // 4:02d}:{15 * (k % 4):02d}', ea, 7.5 if k == pico else 1.0, ea * 4])
    _libro(tmp_path / 'c.xlsx', {
        'Resumen': [['SUMINISTRO', 'EA_TOTAL', 'ERI_TOTAL', 'POT_MAX'],
                    ['700', 900.0, 900.0, 400.0], ['800', 500.0, 100.0, 50.0]],
        'maestro_lib': [['numero_suministro', 'nombre_hoja_exportacion'], ['700', 'cli700']],
        'cli700': hoja})
    reg, avisos = dm.registros_de_maxima(tmp_path / 'c.xlsx', {'700': 400.0, '800': 50.0})
    assert reg['700'][:2] == (f'01/07/2026 {pico // 4:02d}:{15 * (pico % 4):02d}', pytest.approx(30.0))
    # 004:RF-67: con el instante del alimentador, P y Q de ese registro, coincidentes.
    from datetime import datetime as _dt
    k = (pico + 3) % 24
    en_t, _ = dm.registros_de_maxima(tmp_path / 'c.xlsx', {'700': 400.0},
                                    instante=_dt(2026, 7, 1, k // 4, 15 * (k % 4)))
    # 039:RF-37: la media de la hora que termina en el instante, la misma ventana que la máxima de la cabecera; sin la
    # hora completa en la hoja (los tres primeros registros del día), el registro del instante.
    ventana = [j for j in range(k - 3, k + 1) if j >= 0]
    ea_v = [100.0 if j == pico else 10.0 + j for j in ventana]
    eri_v = [7.5 if j == pico else 1.0 for j in ventana]
    assert en_t['700'][1] == pytest.approx(4 * sum(eri_v) / len(eri_v) if len(ventana) == 4 else 4.0)
    assert en_t['700'][2] == pytest.approx(4 * sum(ea_v) / len(ea_v) if len(ventana) == 4 else (10.0 + k) * 4)
    # 004:RF-67, «sin ese registro, RF-66»: un instante que la hoja no trae da el ERI del
    # registro de su POT, con su fecha, y no el ERI/EA del mes.
    fuera, avisos_f = dm.registros_de_maxima(tmp_path / 'c.xlsx', {'700': 400.0},
                                             instante=_dt(2026, 7, 2, 10, 0))
    assert fuera['700'] == (reg['700'][0], pytest.approx(30.0), None)
    assert any('su kVAR con el ERI del registro de su POT' in a for a in avisos_f)
    f_t = fijas_de([{'sed': 'S1', 'pot': 400.0, 'codigo': '700', 'q_registro_kvar': en_t['700'][1],
                     'p_registro_kw': en_t['700'][2]}], Objetivo(kw=1.0, kvar=0.0, medidor='M'))
    assert f_t['S1'].kw == pytest.approx(en_t['700'][2]), 'el kW del instante, no la POT del mes'
    assert '800' not in reg and not avisos, 'sin hoja, nada que decir: sigue con su ERI/EA'
    objetivo = Objetivo(kw=1000.0, kvar=100.0, medidor='M', alimentador='A', fecha='2026-07-01')
    clientes = [{'sed': 'S1', 'pot': 400.0, 'ea': 900.0, 'eri': 900.0, 'codigo': '700',
                 'q_registro_kvar': 30.0, 'fecha_registro': reg['700'][0]},
                {'sed': 'S2', 'pot': 50.0, 'ea': 500.0, 'eri': 100.0, 'codigo': '800'}]
    f = fijas_de(clientes, objetivo)
    assert f['S1'].kvar == pytest.approx(30.0) and 'ERI_DEL_REGISTRO' in f['S1'].derivaciones[0]['metodo']
    assert f['S2'].kvar == pytest.approx(10.0) and f['S2'].derivaciones[0]['metodo'] == 'ERI/EA'
    # Con el FP mínimo del perfil (0,98): el del registro no se toca; el del mes, sí.
    bajo = [{**clientes[0], 'q_registro_kvar': 200.0}, {**clientes[1], 'eri': 400.0}]
    f = fijas_de(bajo, objetivo, fp_minimo=0.98)
    assert f['S1'].kvar == pytest.approx(200.0) and 'compensado' not in f['S1'].derivaciones[0]
    assert f['S2'].derivaciones[0]['compensado']['fp_escrito'] == 0.98


def test_kva_y_fp_calculados_y_marcados(tmp_path):
    """004:RF-30 — sin kVA ni FP en el registro, se calculan con kW y kVAR y se marcan."""
    filas = [['Local Time', 'kW tot', 'kVAR tot', 'PF sign tot us'],
             [INICIO, 300.0, -400.0, 355.0], [INICIO + timedelta(minutes=15), 10.0, 1.0, 99.0]]
    _libro(tmp_path / 'c.xlsx', {'M1': filas})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    assert res.kva == pytest.approx(500.0) and res.kva_calculado
    assert res.fp == pytest.approx(-0.6) and res.fp_calculado, 'kVAR capacitivo: FP negativo'


def test_fp_calculado_acotado_si_el_kva_es_menor_que_el_kw(tmp_path):
    """004:RF-30 — un kVA menor que el kW (L-LL123, octubre de 2026) no da FP > 1: vale 1,
    con su signo, y se avisa."""
    filas = [['Local Time', 'kW tot', 'kVAR tot', 'kVA tot'], [INICIO, 300.0, -20.0, 282.0]]
    _libro(tmp_path / 'c.xlsx', {'M1': filas})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    assert res.fp == pytest.approx(-1.0) and res.fp_calculado
    assert any('acotado a 1' in a for a in res.avisos)


def test_registro_con_kva_negativo_no_es_maximo(tmp_path):
    """004:RF-31 — un registro con kVA negativo (L-LL123: 32 765 kW y −30 818 kVA, desborde
    del contador) no es la máxima y se avisa."""
    filas = [['Local Time', 'kW tot', 'kVAR tot', 'kVA tot'],
             [INICIO, 32765.0, 11483.0, -30818.0], [INICIO + timedelta(minutes=15), 900.0, 100.0, 905.6]]
    _libro(tmp_path / 'c.xlsx', {'M1': filas})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    assert res.kw == pytest.approx(900.0) and 0 < res.fp <= 1
    assert any('kVA negativo' in a for a in res.avisos)


def test_registros_vacios_o_no_numericos_no_son_maximo(tmp_path):
    """004:RF-31 — una celda de kW vacía o con texto no cuenta; tampoco filas sin datos."""
    rng = random.Random(SEMILLA)
    filas, esperado = _medicion(rng, 120, {'kw': 'kW tot', 'kvar': 'kVAR tot'}, vacios=0.3)
    filas.insert(1, [INICIO - timedelta(days=1), None, 'ERROR', None])
    _libro(tmp_path / 'c.xlsx', {'M1': filas})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    assert res.kw == esperado['kw'], f'semilla {SEMILLA}'


def test_empate_toma_el_primero_en_el_tiempo(tmp_path):
    """004:RF-27 — dos registros con el mismo kW máximo: el anterior en el tiempo."""
    t1, t2 = INICIO + timedelta(hours=5), INICIO + timedelta(hours=1)
    _libro(tmp_path / 'c.xlsx', {'M1': [['Local Time', 'kW tot'], [t1, 50.0], [t2, 50.0], [INICIO, 1.0]]})
    assert dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0].fecha == t2.isoformat(sep=' ')


def test_local_time_solo_fecha_usa_timestamp(tmp_path):
    """004:RF-27 — si «Local Time» trae solo el día, la hora sale de «Timestamp»."""
    t = INICIO + timedelta(hours=19, minutes=45)
    _libro(tmp_path / 'c.xlsx', {'M1': [['Local Time', 'Timestamp', 'kW tot'],
                                        [t.date(), t, 70.0], [INICIO.date(), INICIO, 1.0]]})
    assert dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0].fecha == t.isoformat(sep=' ')


def test_medidor_no_hallado_o_sin_kw_sigue_con_los_demas(tmp_path):
    """004:RF-32 — medidor ausente o sin columna de kW: error con libro y hoja, y se sigue."""
    rng = random.Random(SEMILLA)
    buena, esperado = _medicion(rng, 20, {'kw': 'kW tot'})
    _libro(tmp_path / 'c.xlsx', {'SINKW': [['Local Time', 'kVAR tot'], [INICIO, 3.0]], 'OK': buena})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'NADA'), ('', 'SINKW'), ('', 'OK')])
    assert 'NADA' in res[0].error
    assert 'c.xlsx' in res[1].error and 'SINKW' in res[1].error and 'kW' in res[1].error
    assert res[2].kw == esperado['kw']


def test_cancelar_entre_medidores(tmp_path):
    """004:RF-32 — cancelar no deja un medidor a medias: se para antes del siguiente."""
    rng = random.Random(SEMILLA)
    hojas = {m: _medicion(rng, 10, {'kw': 'kW tot'})[0] for m in ('A', 'B', 'C')}
    _libro(tmp_path / 'c.xlsx', hojas)
    vistos = []
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', m) for m in hojas],
                     cancelado=lambda: len(vistos) >= 1, progreso=lambda *a: vistos.append(a))
    assert [r.medidor for r in res] == ['A']


def test_alias_de_la_empresa(tmp_path):
    """004:RF-26 — una cabecera propia de una empresa entra por el JSON de alias (P13)."""
    (tmp_path / 'alias.json').write_text('{"kw": ["Demanda Activa"]}', encoding='utf-8')
    alias = dm.cargar_alias(tmp_path / 'alias.json')
    _libro(tmp_path / 'c.xlsx', {'M1': [['Fecha', 'Demanda Activa'], [INICIO, 12.0]]})
    assert dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0].error
    assert dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')], alias=alias)[0].kw == 12.0
    (tmp_path / 'malo.json').write_text('{"kwh": ["x"]}', encoding='utf-8')
    with pytest.raises(dm.DemandaError, match='kwh'):
        dm.cargar_alias(tmp_path / 'malo.json')


# =========================================================================== curva
def test_curva_del_registro_en_orden_y_fuera_de_to_dict(tmp_path):
    """006:RF-31 — la búsqueda de la máxima conserva la curva de kW y kVAR, ordenada por
    fecha, sin meterla en el resultado que viaja al navegador."""
    rng = random.Random(SEMILLA)
    n = rng.randrange(50, 300)
    filas, esperado = _medicion(rng, n, {'kw': 'kW tot', 'kvar': 'kVAR tot'})
    cab, cuerpo = filas[0], filas[1:]
    rng.shuffle(cuerpo)
    _libro(tmp_path / 'c.xlsx', {'M1': [cab] + cuerpo})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    assert len(res.curva) == n and res.fuera_de_curva == 0, f'semilla {SEMILLA}'
    fechas = [p[0] for p in res.curva]
    assert fechas == sorted(fechas)
    pico = next(p for p in res.curva if p[0] == esperado['fecha'])
    assert pico[1] == esperado['kw'] and pico[2] == esperado['kvar']
    d = res.to_dict()
    assert 'curva' not in d and d['fuera_de_curva'] == 0


def test_curva_deja_fuera_registros_sin_fecha_o_sin_kw(tmp_path):
    """006:RF-37 — registros sin fecha o con kW no numérico quedan fuera y se cuentan."""
    rng = random.Random(SEMILLA)
    n = rng.randrange(40, 200)
    filas, _esperado = _medicion(rng, n, {'kw': 'kW tot', 'kvar': 'kVAR tot'}, vacios=0.3)
    k = filas[0].index('kW tot')
    malos_kw = sum(1 for f in filas[1:] if not isinstance(f[k], float))
    filas.append([None, None] + [7.0] * (len(filas[0]) - 2))      # sin fecha
    _libro(tmp_path / 'c.xlsx', {'M1': filas})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    assert len(res.curva) == n - malos_kw, f'semilla {SEMILLA}'
    assert res.fuera_de_curva == malos_kw + 1


def _curva_sorteada(rng, n: int) -> tuple[list, int]:
    pico = rng.randrange(n)
    curva = [(INICIO + timedelta(minutes=15 * i), 9999.0 if i == pico else rng.uniform(0, 5000),
              rng.uniform(-100, 100)) for i in range(n)]
    return curva, pico


def test_reducir_curva_conserva_la_maxima_y_no_pasa_del_tope():
    """006:RF-39 — la curva reducida no pasa del tope, sigue en orden y la máxima nunca
    desaparece, esté donde esté."""
    rng = random.Random(SEMILLA)
    for _ in range(20):
        n = rng.randrange(1, 40000)
        tope = rng.choice([2, 10, 500, 2000])
        curva, pico = _curva_sorteada(rng, n)
        red = dm.reducir_curva(curva, max_puntos=tope)
        assert len(red) <= max(tope, 2) and len(red) <= n, f'semilla {SEMILLA}, n={n}, tope={tope}'
        assert curva[pico] in red, f'semilla {SEMILLA}, n={n}, tope={tope}'
        assert [p[0] for p in red] == sorted(p[0] for p in red)
        if n <= tope:
            assert red == curva


def test_reducir_curva_por_tramo():
    """006:RF-39 — con desde y hasta, solo el tramo, con sus extremos incluidos."""
    rng = random.Random(SEMILLA)
    curva, _pico = _curva_sorteada(rng, 1000)
    desde, hasta = curva[100][0], curva[299][0]
    red = dm.reducir_curva(curva, desde, hasta, max_puntos=5000)
    assert red == curva[100:300]
    assert dm.reducir_curva(curva, hasta, desde) == []
def _suministros(tmp_path) -> Path:
    return _libro(tmp_path / 'ML.xlsx', {'Hoja1': [
        ['Suministro', 'Suministro Act', 'Cliente', 'Generador', 'VAD', 'SED', 'RADIAL', 'Concesión'],
        [11, 9011, 'C1', '', '', 'E100', 'A101', ''],
        [12, 9012, 'C2', '', '', 'E200', 'A102', ''],
        [13, '0009013', 'C3', '', '', '', 'A103', ''],
        [14.0, 9014.0, 'C4', '', '', 'E400', '', ''],
    ]})


def test_suministros(tmp_path):
    """004:RF-33 — código actual, anterior, SED y radial de cada suministro."""
    filas, avisos = dm.leer_suministros(_suministros(tmp_path))
    assert not avisos
    assert [(s.actual, s.anterior, s.sed, s.radial) for s in filas][:2] == [
        ('9011', '11', 'E100', 'A101'), ('9012', '12', 'E200', 'A102')]


def test_descubre_libro_suministros_por_contenido_y_no_por_nombre(tmp_path):
    """004:RF-58/RF-59 — cualquier nombre sirve y gana el contenido más completo."""
    _libro(tmp_path / 'primera-entrega.xlsx', {'datos': [
        ['Suministro Act', 'SED'], ['1', 'E1'],
    ]})
    vigente = _libro(tmp_path / 'archivo-totalmente-distinto.xlsx', {'control': [
        ['NIS [act]', 'Subestacion'], ['1', 'E1'], ['2', 'E2'], ['3', 'E3'],
    ]})
    _libro(tmp_path / 'notas.xlsx', {'hoja': [['texto'], ['sin contrato']]} )

    assert dm.descubrir_libro_suministros(tmp_path) == vigente


def test_descubre_libro_suministros_desempata_por_actualizacion(tmp_path):
    """004:RF-59 — a igual cobertura, el archivo actualizado más recientemente gana."""
    anterior = _libro(tmp_path / 'a.xlsx', {'datos': [
        ['Suministro Act', 'SED'], ['1', 'E1'],
    ]})
    actual = _libro(tmp_path / 'b.xlsx', {'datos': [
        ['Suministro Act', 'SED'], ['1', 'E1'],
    ]})
    os.utime(anterior, ns=(1_000_000_000, 1_000_000_000))
    os.utime(actual, ns=(2_000_000_000, 2_000_000_000))

    assert dm.descubrir_libro_suministros(tmp_path) == actual


FORMATO_ANTIGUO = {'portada': [['x']], 'resumen': [
    ['Clientes importantes'],
    ['Bitácora', 'Ítem', 'Suministrador', 'Inicio', 'Nis', 'EA', 'ERI', 'ERC', 'Pot', 'MDHP'],
    ['', 1, 'X', '', 11, 1000.5, 200.0, 0, 350.0, 1],
    ['', 2, 'X', '', 9012, 2000.0, 300.0, 0, 400.0, 1],
    ['', 3, 'X', '', 99999, 10.0, 1.0, 0, 5.0, 1],
    ['', 4, 'X', '', 13, 10.0, 1.0, 0, 5.0, 1],
    ['', 5, 'X', '', 11, 1.0, 1.0, 0, 1.0, 1],
]}
FORMATO_NUEVO = {'Resumen': [
    ['Clientes importantes'], [], [],
    ['SUMINISTRO', 'COD_CL', 'CLIENTE', 'SUMINISTRADOR', 'ALIMENTADOR', 'EA_TOTAL', 'ERI_TOTAL',
     'ERC_TOTAL', 'POT_MAX', 'POT_HP', 'POT_FP', 'POT_COINCIDENTE'],
    ['9011', 'c', 'C1', 'X', 'A101', 1500.0, 250.0, 0, 360.0, 300.0, 200.0, 280.0],
    [14, 'c', 'C4', 'X', '', 50.0, 5.0, 0, 20.0, 10.0, 10.0, 10.0],
]}


def test_libro_de_clientes_no_es_candidato_de_suministros(tmp_path):
    """004:RF-62 / 004:RF-63 — los libros de clientes de mayo a septiembre traen una hoja con
    SUMINISTRO y SED; subidos en «Suministros», uno de ellos se tomaba por la tabla de
    suministros. Se reconocen por su hoja «resumen» y quedan fuera, nombrados."""
    clientes = dict(FORMATO_NUEVO)
    clientes['detalle'] = [['SUMINISTRO', 'SED', 'ALIMENTADOR'], ['9011', 'E1', 'A101'],
                           ['9012', 'E2', 'A101'], ['9013', 'E3', 'A101']]
    _libro(tmp_path / '0926clientes.xlsx', clientes)
    vigente = _libro(tmp_path / 'tabla.xlsx', {'datos': [['Suministro Act', 'SED'], ['1', 'E1']]})

    candidatos, de_clientes = dm.libros_de_suministros(tmp_path)

    assert list(candidatos) == [vigente]
    assert de_clientes == ['0926clientes.xlsx']
    assert dm.es_libro_clientes(tmp_path / '0926clientes.xlsx')
    assert not dm.es_libro_clientes(vigente)
    assert dm.descubrir_libro_suministros(tmp_path) == vigente


def test_carpeta_solo_de_clientes_no_da_suministros_y_lo_dice(tmp_path):
    """004:RF-63 — sin candidatos, el error dice que esos libros van en «Clientes importantes»."""
    clientes = dict(FORMATO_NUEVO)
    clientes['detalle'] = [['SUMINISTRO', 'SED'], ['9011', 'E1']]
    _libro(tmp_path / 'ci.xlsx', clientes)
    with pytest.raises(dm.DemandaError, match='ci.xlsx.*Clientes importantes'):
        dm.descubrir_libro_suministros(tmp_path)


def test_libro_explicito_de_clientes_se_rechaza_como_suministros(tmp_path):
    """004:RF-64 — el libro indicado a mano también se comprueba por su contenido."""
    clientes = dict(FORMATO_NUEVO)
    clientes['detalle'] = [['SUMINISTRO', 'SED'], ['9011', 'E1']]
    path = _libro(tmp_path / 'ci.xlsx', clientes)
    with pytest.raises(dm.DemandaError, match='Clientes importantes'):
        dm.descubrir_libro_suministros(path)


def test_indice_de_clientes_no_activa_un_libro_sin_resumen(tmp_path):
    """004:RF-65 — «0926 Clientes_spl.xlsx» (el de suministros) no casa con el patrón y su
    contenido tiene fechas: sin hoja «resumen» no se activa para ningún mes."""
    _libro(tmp_path / 'tabla de suministros.xlsx', {'datos': [
        ['Suministro Act', 'SED', 'Fecha'], ['1', 'E1', datetime(2026, 9, 1)]]})
    _libro(tmp_path / 'unico.xlsx', {'Resumen': [['Nis', 'Fecha', 'EA'], [11, datetime(2026, 5, 2), 10]]})

    por_nombre = {x.nombre: x for x in dm.catalogar_libros_clientes(tmp_path, None, {}, dm.ALIAS)}

    sin = por_nombre['tabla de suministros.xlsx']
    assert (sin.mes, sin.activo) == (None, False)
    assert 'resumen' in ' '.join(sin.avisos)
    assert por_nombre['unico.xlsx'].activo


def test_mes_del_nombre_sale_del_patron_del_perfil():
    """013:RF-3 — el código interpreta los grupos del patrón recibido, no un nombre de
    una distribuidora real incrustado."""
    patron = r'^(?P<mes>0[1-9]|1[0-2])(?P<anio>\d{2})clientesImportantes\.(xlsb|xlsx)$'
    assert dm.mes_de_nombre('0126clientesImportantes.xlsb', patron) == '2026-01'
    assert dm.mes_de_nombre('0726clientesImportantes.xlsx', patron) == '2026-07'
    assert dm.mes_de_nombre('clientes-julio.xlsx', patron) is None
    assert dm.mes_de_nombre('1326clientesImportantes.xlsx', patron) is None


def test_catalogo_acepta_extensiones_y_no_abre_nombres_resueltos(tmp_path, monkeypatch):
    """013:RF-1 / 013:RF-2 / 013:RF-3 — un nombre resuelto basta para catalogar los
    formatos admitidos; abrir esos libros de gran tamaño sería una regresión."""
    patron = r'^(?P<mes>0[1-9]|1[0-2])(?P<anio>\d{2})clientes\.(xls|xlsx|xlsb|xlsm)$'
    nombres = ['0126clientes.xls', '0226clientes.xlsx', '0326clientes.xlsb',
               '0426clientes.xlsm']
    for nombre in nombres:
        (tmp_path / nombre).write_bytes(b'no hace falta abrir')
    monkeypatch.setattr(dm, 'abrir_libro', lambda _p: pytest.fail('no debía abrir el libro'))

    catalogo = dm.catalogar_libros_clientes(tmp_path, patron, {}, dm.ALIAS)

    assert [(x.nombre, x.mes, x.origen_mes, x.activo) for x in catalogo] == [
        ('0126clientes.xls', '2026-01', 'nombre', True),
        ('0226clientes.xlsx', '2026-02', 'nombre', True),
        ('0326clientes.xlsb', '2026-03', 'nombre', True),
        ('0426clientes.xlsm', '2026-04', 'nombre', True),
    ]


def test_catalogo_busca_fecha_interna_solo_si_da_un_mes_inequivoco(tmp_path):
    """013:RF-4 — una fecha interna única asigna mes; cero o varios meses dejan el libro
    pendiente de decisión humana."""
    _libro(tmp_path / 'unico.xlsx', {'Resumen': [
        ['Nis', 'Fecha', 'EA'], [11, datetime(2026, 5, 2), 10],
        [12, datetime(2026, 5, 31), 20],
    ]})
    _libro(tmp_path / 'ambiguo.xlsx', {'Resumen': [
        ['Nis', 'Periodo', 'EA'], [11, datetime(2026, 5, 31), 10],
        [12, datetime(2026, 6, 1), 20],
    ]})
    _libro(tmp_path / 'sin-fecha.xlsx', {'Resumen': [
        ['Nis', 'EA'], [11, 10],
    ]})

    por_nombre = {x.nombre: x for x in dm.catalogar_libros_clientes(tmp_path, None, {}, dm.ALIAS)}

    assert (por_nombre['unico.xlsx'].mes, por_nombre['unico.xlsx'].origen_mes,
            por_nombre['unico.xlsx'].activo) == ('2026-05', 'contenido', True)
    assert (por_nombre['ambiguo.xlsx'].mes, por_nombre['ambiguo.xlsx'].origen_mes,
            por_nombre['ambiguo.xlsx'].activo) == (None, 'sin_mes', False)
    assert (por_nombre['sin-fecha.xlsx'].mes, por_nombre['sin-fecha.xlsx'].origen_mes,
            por_nombre['sin-fecha.xlsx'].activo) == (None, 'sin_mes', False)


def test_asignacion_manual_manda_sobre_nombre_y_contenido(tmp_path, monkeypatch):
    """013:RF-4 — la decisión explícita del operador no se sustituye por inferencias."""
    path = tmp_path / '0126clientesImportantes.xlsx'
    path.write_bytes(b'no abrir')
    patron = r'^(?P<mes>\d{2})(?P<anio>\d{2})clientesImportantes\.xlsx$'
    monkeypatch.setattr(dm, 'abrir_libro', lambda _p: pytest.fail('la asignación manual era suficiente'))

    catalogo = dm.catalogar_libros_clientes(tmp_path, patron, {path.name: '2026-07'}, dm.ALIAS)

    assert len(catalogo) == 1
    assert (catalogo[0].mes, catalogo[0].origen_mes, catalogo[0].activo) == (
        '2026-07', 'manual', True)


def test_duplicado_mensual_usa_el_mas_reciente_y_avisa_ambos(tmp_path, monkeypatch):
    """013:RF-5 — dos libros del mismo mes no se mezclan: gana el `mtime_ns` mayor y la
    elección queda visible en ambos registros."""
    antiguo = tmp_path / '0126clientesImportantes.xlsb'
    nuevo = tmp_path / '0126clientesImportantes.xlsx'
    antiguo.write_bytes(b'antiguo')
    nuevo.write_bytes(b'nuevo')
    os.utime(antiguo, ns=(1_000_000_000, 1_000_000_000))
    os.utime(nuevo, ns=(2_000_000_000, 2_000_000_000))
    patron = r'^(?P<mes>\d{2})(?P<anio>\d{2})clientesImportantes\.(xlsb|xlsx)$'
    monkeypatch.setattr(dm, 'abrir_libro', lambda _p: pytest.fail('el nombre resuelve el mes'))

    catalogo = dm.catalogar_libros_clientes(tmp_path, patron, {}, dm.ALIAS)
    por_nombre = {x.nombre: x for x in catalogo}

    assert not por_nombre[antiguo.name].activo
    assert por_nombre[nuevo.name].activo
    assert all(antiguo.name in ' '.join(x.avisos) and nuevo.name in ' '.join(x.avisos)
               for x in catalogo)


@pytest.mark.parametrize('formato', ['antiguo', 'nuevo'])
def test_clientes_importantes_en_los_dos_formatos(tmp_path, formato):
    """004:RF-34 — hoja resumen, cabecera en otra fila y columnas por nombre."""
    hojas = FORMATO_ANTIGUO if formato == 'antiguo' else FORMATO_NUEVO
    clientes, _avisos = dm.leer_clientes(_libro(tmp_path / 'ci.xlsx', hojas))
    primero = clientes[0]
    if formato == 'antiguo':
        assert (primero.codigo, primero.ea, primero.eri, primero.pot) == ('11', 1000.5, 200.0, 350.0)
    else:
        assert (primero.codigo, primero.ea, primero.eri, primero.pot) == ('9011', 1500.0, 250.0, 360.0)


def test_cliente_repetido_se_avisa(tmp_path):
    """004:RF-34 — un Nis repetido en la hoja resumen se usa una vez y se avisa."""
    clientes, avisos = dm.leer_clientes(_libro(tmp_path / 'ci.xlsx', FORMATO_ANTIGUO))
    assert [c.codigo for c in clientes].count('11') == 1
    assert any('repetido' in a for a in avisos)


def test_cruce_por_codigo_actual_y_si_no_por_el_anterior(tmp_path):
    """004:RF-35 / RF-36 — cruza por «Suministro Act» o «Suministro» y dice por cuál."""
    sums, _ = dm.leer_suministros(_suministros(tmp_path))
    clientes, _ = dm.leer_clientes(_libro(tmp_path / 'ci.xlsx', FORMATO_ANTIGUO))
    cruzados, aparte = dm.cruzar(clientes, sums)
    por = {c.codigo: c for c in cruzados}
    assert (por['11'].cruzado_por, por['11'].sed, por['11'].radial) == ('anterior', 'E100', 'A101')
    assert (por['9012'].cruzado_por, por['9012'].sed) == ('actual', 'E200')
    assert por['11'].ea == 1000.5 and por['11'].pot == 350.0
    nuevos, _ = dm.leer_clientes(_libro(tmp_path / 'cn.xlsx', FORMATO_NUEVO))
    cruzados, _ = dm.cruzar(nuevos, sums)
    assert {c.codigo: c.cruzado_por for c in cruzados} == {'9011': 'actual', '14': 'anterior'}


def test_nombre_del_cliente_desde_suministros(tmp_path):
    """004:RF-71 — el libro mensual sin nombre (formato antiguo) toma el de suministros; el del libro mensual manda."""
    sums, _ = dm.leer_suministros(_suministros(tmp_path))
    assert [s.nombre for s in sums] == ['C1', 'C2', 'C3', 'C4']
    antiguos, _ = dm.leer_clientes(_libro(tmp_path / 'ci.xlsx', FORMATO_ANTIGUO))
    assert {c.nombre for c in antiguos} == {''}
    cruzados, _ = dm.cruzar(antiguos, sums)
    assert {c.codigo: c.nombre for c in cruzados} == {'11': 'C1', '9012': 'C2'}
    nuevos, _ = dm.leer_clientes(_libro(tmp_path / 'cn.xlsx', FORMATO_NUEVO))
    from dataclasses import replace

    con_nombre = [replace(c, nombre=f'del libro {c.codigo}') for c in nuevos]
    cruzados, _ = dm.cruzar(con_nombre, sums)
    assert {c.codigo: c.nombre for c in cruzados} == {'9011': 'del libro 9011', '14': 'del libro 14'}


def test_clientes_sin_filtrar_por_alimentador(tmp_path):
    """004:RF-36 — se cruzan todos los clientes del libro, de cualquier radial."""
    sums, _ = dm.leer_suministros(_suministros(tmp_path))
    clientes, _ = dm.leer_clientes(_libro(tmp_path / 'ci.xlsx', FORMATO_ANTIGUO))
    cruzados, _ = dm.cruzar(clientes, sums)
    assert {c.radial for c in cruzados} == {'A101', 'A102'}


def test_no_cruzados_con_motivo(tmp_path):
    """004:RF-37 — sin suministro, o con suministro sin SED: aparte y con el motivo."""
    sums, _ = dm.leer_suministros(_suministros(tmp_path))
    clientes, _ = dm.leer_clientes(_libro(tmp_path / 'ci.xlsx', FORMATO_ANTIGUO))
    _cruzados, aparte = dm.cruzar(clientes, sums)
    motivos = {c.codigo: c.motivo for c in aparte}
    assert 'no está en el libro de suministros' in motivos['99999']
    assert 'sin SED' in motivos['13'] or 'no tiene SED' in motivos['13']


def test_codigos_numero_o_texto_son_el_mismo():
    """004:RF-35 — ``1234.0``, ``'1234'`` y ``'001234'`` cruzan; los alfanuméricos sin separadores."""
    assert dm.clave_codigo(1234.0) == dm.clave_codigo('1234') == dm.clave_codigo(' 001234')
    assert dm.clave_codigo('M-AB 12') == dm.clave_codigo('m_ab12')


def test_excel_de_salida(tmp_path):
    """004:RF-38 — un libro con la cabecera, los clientes cruzados y los no cruzados."""
    destino = dm.escribir_excel(
        tmp_path / 'salida.xlsx',
        cabecera=[{'alimentador': 'A1', 'medidor': 'M1', 'kw': 5.0, 'hojas': ['M1'], 'fp_calculado': True}],
        clientes=[{'codigo': '11', 'sed': 'E1', 'ea': 3.0}],
        no_cruzados=[{'codigo': '99', 'motivo': 'no está'}],
    )
    wb = openpyxl.load_workbook(destino)
    assert wb.sheetnames == ['Cabecera', 'Clientes', 'No cruzados']
    assert wb['Cabecera']['F2'].value == 5.0 and wb['Cabecera']['K2'].value == 'sí'
    assert wb['Clientes']['F2'].value == 'E1'
    assert wb['No cruzados']['K2'].value == 'no está'


# =========================================================================== memoria
#: 004:RF-108: lo que puede crecer la memoria por cada registro más de cabecera que se guarda en un resultado (la curva y
#: las tensiones compactas son unos 44 bytes); con tuplas, fechas y un diccionario eran unos 310.
BYTES_POR_REGISTRO_GUARDADO = 64


def _libro_grande(path: Path, rng, medidores: list[str], registros: int) -> Path:
    """Un libro de cabecera grande, escrito por filas: una hoja por medidor con kW, kVAR y tensión."""
    wb = openpyxl.Workbook(write_only=True)
    for medidor in medidores:
        hoja = wb.create_sheet(medidor)
        hoja.append(['Local Time', 'kW tot', 'kVAR tot', 'Vll avg'])
        for i in range(registros):
            kw = round(rng.uniform(100, 4000), 1)
            hoja.append([INICIO + timedelta(minutes=15 * i), kw, round(kw * rng.uniform(-0.3, 0.5), 1),
                         round(rng.uniform(9800, 10200), 1)])
    wb.save(path)
    return path


def test_memoria_de_maximas_no_crece_con_las_curvas_de_cada_medidor(tmp_path):
    """004:RF-108 — con 4N medidores, el pico de memoria (tracemalloc) no pasa del de N más lo que ocupan, compactas,
    las curvas y tensiones de los 3N de más: con una tupla y un diccionario por registro, unos 230 medidores de un año
    pasaban de 2 GB. Medidores y registros, sorteados."""
    import gc
    import tracemalloc

    rng = random.Random(SEMILLA)
    n = rng.randint(2, 3)
    registros = rng.randint(4000, 6000)
    medidores = [f'M{k:02d}' for k in rng.sample(range(100), 4 * n)]
    libro = _libro_grande(tmp_path / 'cabecera.xlsx', rng, medidores, registros)

    def pico(cuantos: int) -> int:
        gc.collect()
        tracemalloc.start()
        try:
            res = dm.maximas([libro], [('', m) for m in medidores[:cuantos]])
            assert all(r.error is None and len(r.curva) == registros and len(r.tensiones) == registros for r in res)
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    uno, cuatro = pico(n), pico(4 * n)
    cota = int(1.1 * uno) + 3 * n * registros * BYTES_POR_REGISTRO_GUARDADO
    assert cuatro <= cota, (f'pico con {4 * n} medidores: {cuatro / 2**20:.1f} MB; con {n}: {uno / 2**20:.1f} MB; '
                            f'cota {cota / 2**20:.1f} MB ({registros} registros, semilla {SEMILLA})')


def test_curva_y_tensiones_compactas_se_leen_como_la_lista_y_el_diccionario():
    """004:RF-108 — la curva y las tensiones compactas dan lo mismo que la lista de tuplas y el diccionario: recorrido,
    índice, corte, igualdad, búsqueda por fecha y copia; lo que no cabe sin cambiar se queda como venía."""
    import copy
    import pickle

    rng = random.Random(SEMILLA)
    filas = [(INICIO + timedelta(minutes=15 * i, microseconds=rng.randrange(10)), rng.uniform(-50, 5000),
              None if rng.random() < 0.2 else rng.uniform(-900, 900)) for i in range(rng.randint(5, 300))]
    curva = dm.CurvaMedida.desde(filas)
    assert isinstance(curva, dm.CurvaMedida)
    assert list(curva) == filas and curva == filas and len(curva) == len(filas)
    assert curva[0] == filas[0] and curva[-1] == filas[-1] and curva[1:4] == filas[1:4]
    assert pickle.loads(pickle.dumps(curva)) == filas and copy.deepcopy(curva) == filas
    assert dm.reducir_curva(curva, max_puntos=10) == dm.reducir_curva(filas, max_puntos=10)
    assert dm.CurvaMedida.desde([]) == [] and not dm.CurvaMedida.desde([])
    con_entero = [(INICIO, 5, None)]
    assert type(dm.CurvaMedida.desde(con_entero)) is list and dm.CurvaMedida.desde(con_entero) == con_entero

    tensiones = {f: (rng.uniform(9000, 11000), rng.choice(['Vll avg', 'promedio de Vll ab'])) for f, _p, _q in filas}
    compactas = dm.TensionesMedidas.desde(tensiones)
    assert isinstance(compactas, dm.TensionesMedidas)
    assert compactas == tensiones and dict(compactas) == tensiones
    f = rng.choice(list(tensiones))
    assert compactas.get(f) == tensiones[f] and f in compactas
    assert compactas.get(INICIO - timedelta(days=1)) is None and compactas.get('no es fecha') is None
    assert pickle.loads(pickle.dumps(compactas)) == tensiones
    assert type(dm.TensionesMedidas.desde({'x': (1.0, 'V')})) is dict


def test_cabecera_no_deja_abiertos_todos_los_libros(tmp_path, monkeypatch):
    """004:RF-108 — un .xls se lee entero al abrirlo: con los K libros de la carpeta abiertos a la vez, la memoria crecía
    con cada libro. Con el tope a cero nunca hay más de un libro abierto, cada uno se abre como mucho dos veces (sus
    hojas y sus medidores) aunque los medidores vengan mezclados, y las máximas salen en el orden pedido e iguales a
    las de leerlos con todos abiertos. K, medidores y registros, sorteados."""
    import weakref

    rng = random.Random(SEMILLA)
    k = rng.randint(3, 6)
    medidores = {f'L{j}': [f'L{j}M{i}' for i in range(rng.randint(1, 3))] for j in range(k)}
    for nombre, suyos in medidores.items():
        hojas = {m: _medicion(rng, rng.randint(20, 60), {'kw': 'kW tot'})[0] for m in suyos}
        _libro(tmp_path / f'{nombre}.xlsx', hojas)
    pares = [('', m) for suyos in medidores.values() for m in suyos]
    rng.shuffle(pares)
    juntos = dm.maximas([tmp_path], pares)

    original, vivos, abiertos, maximo = dm.abrir_libro, set(), [], [0]

    class Libro:
        """El libro de siempre, contando cuántos hay abiertos a la vez."""

        def __init__(self, path):
            self._libro, self.nombre, self._ficha = original(path), Path(path).name, object()
            vivos.add(self._ficha)
            weakref.finalize(self, vivos.discard, self._ficha)
            maximo[0] = max(maximo[0], len(vivos))
            abiertos.append(self.nombre)

        def __getattr__(self, nombre):
            return getattr(self._libro, nombre)

        def close(self):
            vivos.discard(self._ficha)
            self._libro.close()

    monkeypatch.setattr(dm, 'abrir_libro', Libro)
    monkeypatch.setattr(dm, 'LIBROS_ABIERTOS_MAX_BYTES', 0, raising=False)
    uno_a_uno = dm.maximas([tmp_path], pares)
    assert maximo[0] <= 1, f'{maximo[0]} libros abiertos a la vez de {k} (semilla {SEMILLA})'
    assert all(abiertos.count(x) <= 2 for x in abiertos) and len(set(abiertos)) == k, abiertos
    assert [r.medidor for r in uno_a_uno] == [m for _a, m in pares]
    assert [r.to_dict() for r in uno_a_uno] == [r.to_dict() for r in juntos]
    assert all(a.curva == b.curva for a, b in zip(uno_a_uno, juntos))


# =========================================================================== datos reales
REAL = os.environ.get('CSG_DEMANDA_DIR', '').strip()
real = pytest.mark.skipif(not REAL or not Path(REAL).is_dir(),
                          reason='CSG_DEMANDA_DIR no apunta a la carpeta de la distribuidora')


def _sub(prefijo: str) -> Path:
    return next(p for p in Path(REAL).iterdir() if p.is_dir() and p.name.startswith(prefijo))


@real
def test_real_casi_todos_los_medidores_tienen_su_maxima():
    """004:RF-24 a RF-28 — con los libros reales, los medidores del libro dan su máxima."""
    meds = dm.leer_medidores(next(_sub('1.').iterdir()))
    alimentadores = list(dict.fromkeys(m.alimentador for m in meds))
    pares = [(a, m) for a in alimentadores for m in dm.medidores_de(meds, a)]
    res = dm.maximas([_sub('2.')], pares)
    ok = [r for r in res if r.error is None]
    assert len(ok) >= 0.9 * len(res), f'{len(ok)} de {len(res)} con máxima'
    for r in ok:
        assert r.fecha and r.kw is not None
        assert r.fp is None or -1 <= r.fp <= 1


@pytest.mark.parametrize('rotulo, central', [
    ('Barra CT10KV', True), ('CT_Barra10KV', True), ('CT_Barra22,9KV', True), ('Barra CT', True),
    ('CTBarra', True), ('Barra10KV', False), ('Barra60kv_T1', False), ('Barra', False)])
def test_central_de_barra_por_su_rotulo(rotulo, central):
    """022:RF-44, 022:RF-85 — «Barra CT10KV» (CT_PEDREG en el libro real) es una central;
    antes se sumaba como un transformador más de la barra."""
    assert dm._es_central(dm.normalizar(rotulo)) is central


@pytest.mark.parametrize('medidor, rotulo, t', [
    ('B-PA6T2', 'Barra60KV', 'T2'), ('B-IN6T1', 'Barra60kv_T1', 'T1'), ('TA6TR2', 'Barra60KV', 'T2'),
    ('CAB1T2', 'Barra', 'T2'), ('X', 'Barra22.9KV_T3', 'T3'), ('PO_BARRA 10KV', 'Barra', '')])
def test_transformador_de_cada_medidor(medidor, rotulo, t):
    """022:RF-87 — el transformador sale del rótulo o del nombre del medidor."""
    assert dm.transformador_de(medidor, rotulo) == t


def test_set_con_tres_transformadores_suma_los_tres():
    """022:RF-84, 022:RF-87 — tres transformadores en 60 kV (sorteados de 1 a 3 y con
    puntas en registros distintos): el instante es la máxima de la suma, no la de uno; un
    transformador medido solo en 60 kV se avisa."""
    from convertersmartgrid.dominio.estructura import estructura_de_dict

    rng = random.Random(SEMILLA)
    n = rng.randint(1, 3)
    e = estructura_de_dict({'zonales': [{'nombre': 'Z', 'sets': [
        {'codigo': 'SET X', 'nombre': 'Equis', 'siglas': ['X'], 'alimentadores': ['X101']}]}]})
    ms = [dm.MedidorBarra(f'B-X6T{i}', 60.0, 'SET X', False, i, rotulo=f'Barra60KV_T{i}')
          for i in range(1, n + 1)] + [dm.MedidorBarra('B-X1T1', 10.0, 'SET X', False, 9)]
    barras, avisos = dm.barras_de_calibracion(e, ms, ['X101'], {'X101': 10.0})
    alta = next(b for b in barras if b.alta)
    assert alta.transformadores == {f'B-X6T{i}': f'T{i}' for i in range(1, n + 1)}
    assert any('transformadores medidos en 60 kV' in a for a in avisos) == (n > 1)
    t0 = datetime(2026, 7, 1)
    # Registros horarios: la hora es el registro (004:RF-112); aquí se mira otra cosa.
    curvas = [[(t0 + timedelta(hours=k), (500.0 if k == i else 100.0), 0.0) for k in range(6)]
              for i in range(1, n + 1)]
    mx = dm.maxima_de_barra(curvas)
    # Cada transformador tiene su punta en otro registro: con varios, la suma empata y
    # vale el primero; con uno, su punta.
    assert mx['kw'] == pytest.approx(500.0 + 100.0 * (n - 1))
    assert mx['fecha'] == t0 + timedelta(hours=1)


def test_medidor_ct_es_central_termica(tmp_path):
    """022:RF-44 — un medidor de barra que empieza por CT es una central térmica aunque su
    rótulo solo diga «Barra» (usuario, 2026-10-27)."""
    filas = [['codigo alimentador', 'Medidor', 'Nivel Tension', 'SET'],
             ['Barra', 'CT_PEDREG', 10, 'SET 65'], ['Barra', 'B-PE1T1', 10, 'SET 65']]
    _libro(tmp_path / 'm.xlsx', {'h': filas})
    por = {m.medidor: m.central for m in dm.leer_medidores_de_barra(tmp_path / 'm.xlsx')}
    assert por == {'CT_PEDREG': True, 'B-PE1T1': False}


def test_medidores_de_barra_pegados_con_y():
    """022:RF-85 — B1T1_V18YB1T1_V19YB1T1_V8 son tres medidores; B-SPIT1 o CHNB1T1, uno."""
    assert dm._partir_medidores_de_barra('B1T1_V18YB1T1_V19YB1T1_V8') == ['B1T1_V18', 'B1T1_V19', 'B1T1_V8']
    assert dm._partir_medidores_de_barra('B-SPIT1') == ['B-SPIT1']
    assert dm._partir_medidores_de_barra('CHNB1T1') == ['CHNB1T1']
    assert dm._kv_del_rotulo('Barra22,9KV_T2') == 22.9 and dm._kv_del_rotulo('Barra') is None


@real
def test_real_barras_de_60_kv_casan_con_su_set_y_llevan_toda_la_set():
    """022:RF-84, 022:RF-85, 022:RF-86 — el libro real de medidores trae filas de barra de
    60 kV (ALIMENTADOR «Barra…», MEDIDOR, nivel y SET); cada una casa con una SET de la
    estructura de una distribuidora real, y todo alimentador de esa SET queda en una barra con el
    instante de la de 60 kV. Si falla, solo se dicen recuentos y siglas, no medidas."""
    import json

    from convertersmartgrid.dominio.estructura import estructura_de_dict

    raiz = Path(__file__).resolve().parents[1]
    e = estructura_de_dict(json.loads((raiz / 'config' / 'perfiles' / 'electro_dunas.estructura.json')
                                      .read_text(encoding='utf-8')))
    libro = next(p for p in sorted(_sub('1.').iterdir()) if p.suffix.lower().startswith('.xls'))
    ms = dm.leer_medidores_de_barra(libro)
    assert ms, 'el libro no trae filas «Barra» en su columna de alimentador'
    alta = [m for m in ms if m.kv is not None and dm.KV_MAX_MEDIA < m.kv <= dm.KV_MAX_SUBTRANSMISION]
    niveles = sorted({m.kv for m in ms if m.kv is not None})
    assert alta, f'ninguna fila de barra de 60 kV; niveles leídos: {niveles}'
    sin_set = sorted({f'{m.medidor}: «{m.siglas}»' for m in alta
                      if e.set_de_texto(m.siglas) is None and e.set_de_medidor(m.medidor) is None})
    assert not sin_set, f'filas de 60 kV cuya columna SET no casa con la estructura: {sin_set}'
    alimentadores = sorted(e.alimentadores)
    barras, _avisos = dm.barras_de_calibracion(e, ms, alimentadores, {})
    sets_alta = {b.set_codigo for b in barras if b.alta}
    assert sets_alta, 'ninguna barra de 60 kV con su SET'
    con_instante = {f for b in barras if b.alta or b.de_alta for f in b.alimentadores}
    faltan = sorted(f for f in alimentadores if e.set_de(f).codigo in sets_alta and f not in con_instante)
    assert not faltan, f'alimentadores de una SET con 60 kV sin su instante: {faltan}'


@real
def test_real_los_dos_formatos_de_clientes_cruzan():
    """004:RF-34 a RF-37, 025:RF-1 — cada libro de clientes, de cada año, cruza casi entero
    con el de suministros."""
    from convertersmartgrid.aplicacion.libros_por_anio import arbol_de_libros

    sums, _ = dm.leer_suministros(next(_sub('3.').iterdir()))
    libros = arbol_de_libros(_sub('4.'))
    assert libros
    for libro in libros:
        clientes, _ = dm.leer_clientes(libro.ruta)
        cruzados, aparte = dm.cruzar(clientes, sums)
        assert len(cruzados) + len(aparte) == len(clientes)
        assert len(cruzados) >= 0.5 * len(clientes), libro.relativa
        assert {c.cruzado_por for c in cruzados} <= {'actual', 'anterior'}


# =========================================================================== central térmica
def _central(rng, n: int = 400, *, signo_llegada: int = 1, signo_salida: int = 1,
             raros: int = 0, parada_en: int | None = None, desfase: int = 0):
    """Cuatro curvas ``(fecha, kW, kVAR)`` de un alimentador con una central en serie en su
    troncal, como NA295: aguas arriba entre la SET y la central, aguas abajo tras ella.

    Flujos que salen de la barra de la central, positivos: generación = salida + llegada.
    El medidor exporta la llegada o la salida con ``signo_*``; ``raros`` registros llevan
    una transferencia de carga aguas arriba (un salto que no es demanda); con
    ``parada_en`` la central está parada (consumo de auxiliares) en ese registro.
    """
    cab, gen, lle, sal, esperado = [], [], [], [], {}
    raro = set(rng.sample(range(n), raros)) if raros else set()
    mejor = None
    for i in range(n):
        t = INICIO + timedelta(minutes=15 * i)
        arriba = round(rng.uniform(600, 1100), 1) + (6000.0 if i in raro else 0.0)
        abajo = round(rng.uniform(5000, 9500), 1)
        # Se sortea siempre: saltarse el sorteo con la central parada cambiaba el resto de
        # la serie y la máxima pasaba a otro registro (fallaba con 86 de 300 semillas).
        g = round(rng.uniform(0, 9600), 1)
        if i == parada_en:
            g = -110.0
        qa, qb, qg = round(arriba * 0.3, 1), round(abajo * 0.2, 1), round(-0.06 * g, 1)
        llegada, q_lle = g - abajo, qg - qb
        cab.append((t, arriba - llegada, qa - q_lle))
        gen.append((t, g, qg))
        lle.append((t + timedelta(minutes=15 * desfase), signo_llegada * llegada,
                    signo_llegada * q_lle))
        sal.append((t, signo_salida * abajo, signo_salida * qb))
        if i not in raro and (mejor is None or arriba + abajo > mejor[0]):
            mejor = (arriba + abajo, t, arriba, abajo, g)
    esperado = {'fecha': mejor[1], 'demanda': mejor[0], 'arriba': mejor[2],
                'abajo': mejor[3], 'generacion': mejor[4]}
    return cab, gen, lle, sal, esperado


def test_central_deduce_los_signos_por_el_balance():
    """021:RF-28, 021:RF-29 — sea cual sea el signo con que el medidor exporta la llegada y
    la salida, el balance de la barra (generación = salida + llegada) los delata."""
    for sl, ss in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        rng = random.Random(SEMILLA)
        cab, gen, lle, sal, esp = _central(rng, signo_llegada=sl, signo_salida=ss)
        r = dm.demanda_con_central(cab, gen, lle, sal)
        assert r.error is None, r
        assert (r.signo_llegada, r.signo_salida) == (sl, ss)
        assert r.desbalance_mediana_kw == pytest.approx(0.0, abs=1e-6)


def test_central_sin_balance_no_calibra():
    """021:RF-30 — si ninguna combinación cuadra el balance, se dice su mediana y no se usa."""
    rng = random.Random(SEMILLA)
    cab, gen, lle, sal, _ = _central(rng)
    lle = [(t, rng.uniform(-9000, 9000), q) for t, _kw, q in lle]
    r = dm.demanda_con_central(cab, gen, lle, sal)
    assert r.error and 'balance' in r.error and 'mediana' in r.error
    assert r.desbalance_mediana_kw > 0.05 * r.generacion_max_kw


def test_021_rf95_con_central_el_objetivo_es_la_mayor_demanda_con_la_central_despachando():
    """021:RF-95, 021:RF-90 — el objetivo es el registro de mayor demanda con la central despachando, con los cuatro
    medidores de ese instante, aunque la búsqueda dé la fecha de la máxima de la cabecera: NA205 quedaba con la central
    parada en todos los casos. Si no despachó en ningún registro, el de la máxima de la cabecera; con un instante
    pedido, manda el pedido."""
    rng = random.Random(SEMILLA)
    cab, gen, lle, sal, esp = _central(rng, signo_llegada=-1)
    tope = max(g for _t, g, _q in gen)
    demanda = {c[0]: c[1] - ll[1] + s[1] for c, ll, s in zip(cab, lle, sal, strict=True)}     # llegada con signo -1
    esperado = max((t for t, g, _q in gen if g >= dm.CENTRAL_DESPACHA * tope), key=demanda.get)
    pico = max(cab, key=lambda p: (p[1], -p[0].timestamp()))
    r = dm.demanda_con_central(cab, gen, lle, sal, de_cabecera=pico[0])
    assert r.error is None, r
    assert r.fecha == esperado.isoformat(sep=' ') and not r.coincidente
    assert r.demanda_kw == pytest.approx(demanda[esperado])
    assert r.generacion_kw == next(g for t, g, _q in gen if t == esperado) >= dm.CENTRAL_DESPACHA * tope
    assert r.cabecera_kw == pytest.approx(next(kw for t, kw, _q in cab if t == esperado))
    otro = cab[3][0]
    assert dm.demanda_con_central(cab, gen, lle, sal, None, otro, de_cabecera=pico[0]).fecha == otro.isoformat(sep=' ')
    puntos, info = dm.curva_de_demanda(cab, gen, lle, sal, de_cabecera=pico[0])
    assert puntos and info.fecha == r.fecha

    # Parada todo el mes elegido: despacha solo en el primer registro, que es del mes anterior.
    mes = datetime(2026, 9, 1)
    salto = mes - cab[1][0]
    def mover(curva, kw):
        return [curva[0]] + [(t + salto, kw(i, v), q) for i, (t, v, q) in enumerate(curva) if i]
    gen2 = mover(gen, lambda _i, _v: -110.0)
    lle2 = mover(lle, lambda i, _v: -(-110.0 - sal[i][1]))
    cab2 = mover(cab, lambda i, v: v - lle[i][1] + (-(110.0 + sal[i][1])) * -1)
    sal2 = mover(sal, lambda _i, v: v)
    pico2 = max(cab2[1:], key=lambda p: (p[1], -p[0].timestamp()))
    parada = dm.demanda_con_central(cab2, gen2, lle2, sal2, '2026-09', de_cabecera=pico2[0])
    assert parada.error is None, parada
    assert parada.fecha == pico2[0].isoformat(sep=' ') and parada.generacion_kw == -110.0
    assert dm.demanda_con_central(cab2, gen2, lle2, sal2, '2026-09').fecha == parada.fecha


def test_central_descarta_los_registros_raros_de_aguas_arriba():
    """021:RF-32 — una transferencia de carga aguas arriba (un salto de 6 MW) no es la
    máxima: se descarta por estar a más de 3 rangos intercuartílicos y se cuenta."""
    rng = random.Random(SEMILLA)
    cab, gen, lle, sal, esp = _central(rng, raros=5)
    r = dm.demanda_con_central(cab, gen, lle, sal)
    assert r.descartados == 5
    # 021:RF-95: la mayor demanda entre los registros que valen; la transferencia no lo es.
    # Los raros, por su salto aguas arriba (cabecera + llegada = aguas arriba, > 6 MW solo en ellos), no por ser la mayor
    # cabecera: con una generación alta, la mayor cabecera es a veces un registro normal (fallaba con 27 de 400 semillas).
    raros = {cab[i][0] for i in range(len(cab)) if cab[i][1] + lle[i][1] > 6000.0}
    assert len(raros) == 5
    assert r.fecha not in {x.isoformat(sep=' ') for x in raros}


def test_central_solo_con_los_registros_comunes():
    """021 (casos límite) — fechas que no casan entre los cuatro medidores no se usan."""
    rng = random.Random(SEMILLA)
    cab, gen, lle, sal, _ = _central(rng, n=100, desfase=10)
    r = dm.demanda_con_central(cab, gen, lle, sal)
    assert r.registros_comunes == 90
    assert r.registros_cabecera == 100


@real
def test_real_na295_con_su_central():
    """021:RF-28, 021:RF-29, 021:RF-30, 021:RF-31, 021:RF-32, 021:RF-34, 021:RF-95 — NA295 con la central de Nasca: CT_BH4 NA
    (generación), CTNA_BH2 (llegada desde la SET) y CTNA_BH1 (salida a la carga). El objetivo es el registro de mayor
    demanda con la central despachando, el 2026-08-20 16:45.

    Con el mes de la medición (2026-08), como la web (013:RF-11): sin él, la máxima salía de
    todos los libros y cambió el 2026-10-27, cuando entraron los de octubre de 2026."""
    cab = dm.Cabecera([_sub('2.')])
    alimentador = codigo_real('NA295')                 # LIMPIEZA-CODIGOS: el real, de la lista local
    curvas = {m: cab.maxima(m).curva for m in (alimentador, 'CT_BH4 NA', 'CTNA_BH2', 'CTNA_BH1')}
    r = dm.demanda_con_central(curvas[alimentador], curvas['CT_BH4 NA'], curvas['CTNA_BH2'],
                               curvas['CTNA_BH1'], periodo='2026-08')
    assert r.error is None, r
    assert (r.signo_llegada, r.signo_salida) == (1, 1)
    assert r.fecha == '2026-08-20 16:45:00'
    cabecera = {f.isoformat(sep=' '): kw for f, kw, *_ in curvas[alimentador]}
    generacion = {f.isoformat(sep=' '): kw for f, kw, *_ in curvas['CT_BH4 NA']}
    assert r.cabecera_kw == cabecera[r.fecha]
    assert r.generacion_kw == generacion[r.fecha] >= dm.CENTRAL_DESPACHA * r.generacion_max_kw
    assert r.descartados > 0 and r.demanda_kw == pytest.approx(r.arriba_kw + r.abajo_kw)


def test_curva_de_demanda_registro_a_registro():
    """021:RF-47 — la demanda de cada registro común, aguas arriba + aguas abajo, con los
    signos del balance; la del registro del objetivo es la del objetivo."""
    rng = random.Random(SEMILLA)
    cab, gen, lle, sal, esp = _central(rng, n=60, signo_llegada=-1)
    puntos, res = dm.curva_de_demanda(cab, gen, lle, sal)
    assert len(puntos) == 60 and res.error is None
    fila = next(p for p in puntos if p[0] == esp['fecha'])
    assert fila[1] == pytest.approx(esp['demanda'])
    objetivo = next(p for p in puntos if p[0].isoformat(sep=' ') == res.fecha)
    assert objetivo[1] == pytest.approx(res.demanda_kw)


def test_la_maxima_del_mes_elegido(tmp_path):
    """013:RF-11 — con un mes elegido, la máxima de ese mes; la curva sigue entera."""
    rng = random.Random(SEMILLA)
    n = 4 * 24 * 40                                   # 40 días: julio y parte de agosto
    completo, esperado = _medicion(rng, n, {'kw': 'kW tot', 'kvar': 'kVAR tot'}, pico=n - 10)
    assert esperado['fecha'].month == 8
    _libro(tmp_path / 'c.xlsx', {'M1': completo})
    todo = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    julio = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')], periodo='2026-07')[0]
    assert todo.fecha.startswith('2026-08') and julio.fecha.startswith('2026-07')
    assert julio.kw < todo.kw and len(julio.curva) == len(todo.curva)
    vacio = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')], periodo='2026-03')[0]
    assert vacio.error and '2026-03' in vacio.error


def test_junto_a_la_del_mes_la_del_periodo_y_su_mes(tmp_path):
    """013:RF-14 — con un mes elegido, junto a su máxima, la de todo el periodo leído y el mes en
    que ocurrió; sin mes elegido o con el año entero no hace falta."""
    rng = random.Random(SEMILLA)
    n = 4 * 24 * 40
    completo, _esperado = _medicion(rng, n, {'kw': 'kW tot', 'kvar': 'kVAR tot'}, pico=n - 10)
    _libro(tmp_path / 'c.xlsx', {'M1': completo})
    todo = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')])[0]
    julio = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')], periodo='2026-07')[0]
    assert julio.maxima_periodo == {'fecha': todo.fecha, 'kw': todo.kw, 'mes': '2026-08'}
    assert julio.to_dict()['maxima_periodo']['mes'] == '2026-08'
    assert todo.maxima_periodo is None
    assert dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')], periodo='2026')[0].maxima_periodo is None


def test_el_registro_de_un_instante(tmp_path):
    """021:RF-50, 021:RF-53 — con un instante, el registro de esa fecha y hora, no la máxima; sin
    registro en ese instante, se dice."""
    rng = random.Random(SEMILLA)
    completo, _ = _medicion(rng, 50, {'kw': 'kW tot', 'kvar': 'kVAR tot'})
    _libro(tmp_path / 'c.xlsx', {'M1': completo})
    t = INICIO + timedelta(minutes=15 * 7)
    k = completo[0].index('kW tot')
    hora = [f[k] for f in completo[1:] if t - timedelta(minutes=45) <= f[0] <= t]
    r = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')], instante=t)[0]
    # 004:RF-115: en un instante, la media de la hora que termina en él.
    assert r.fecha == t.isoformat(sep=' ') and len(hora) == 4 and r.kw == pytest.approx(sum(hora) / 4)
    fuera = dm.maximas([tmp_path / 'c.xlsx'], [('', 'M1')], instante=t + timedelta(days=99))[0]
    assert fuera.error and 'sin registro' in fuera.error


def test_central_en_el_instante_coincidente():
    """021:RF-51 — las zonas y la generación de la central, del registro coincidente; si es
    un registro raro, se usa igual y se avisa."""
    rng = random.Random(SEMILLA)
    cab, gen, lle, sal, esp = _central(rng, n=80, raros=1)
    t = cab[10][0]
    r = dm.demanda_con_central(cab, gen, lle, sal, instante=t)
    assert r.error is None and r.fecha == t.isoformat(sep=' ')
    assert r.generacion_kw == gen[10][1]
    raro = next(p[0] for p in cab if (p[1] + next(x[1] for x in lle if x[0] == p[0])) > 5000)
    r2 = dm.demanda_con_central(cab, gen, lle, sal, instante=raro)
    assert r2.fecha == raro.isoformat(sep=' ') and any('fuera de lo normal' in a for a in r2.avisos)
    # 028:RF-28: «Todo 2026» también vale con central; comparado con «AAAA-MM», daba error.
    anio = dm.demanda_con_central(cab, gen, lle, sal, periodo=str(t.year))
    assert anio.error is None and anio.fecha.startswith(str(t.year))
    assert dm.demanda_con_central(cab, gen, lle, sal, periodo=str(t.year + 1)).error
    r3 = dm.demanda_con_central(cab, gen, lle, sal, periodo='2026-07')
    assert r3.fecha.startswith('2026-07')


def test_nombre_del_cliente_en_el_cruce(tmp_path):
    """004:RF-56, 004:RF-57 — el nombre de la columna «CLIENTE»; el formato antiguo no lo
    trae y queda vacío; el Excel del cruce lleva la columna «Cliente»."""
    from openpyxl import load_workbook

    nuevos, _ = dm.leer_clientes(_libro(tmp_path / 'cn.xlsx', FORMATO_NUEVO))
    assert [c.nombre for c in nuevos] == ['C1', 'C4']
    antiguos, _ = dm.leer_clientes(_libro(tmp_path / 'ci.xlsx', FORMATO_ANTIGUO))
    assert {c.nombre for c in antiguos} == {''}
    destino = dm.escribir_excel(tmp_path / 'x.xlsx', clientes=[c.to_dict() for c in nuevos])
    hoja = load_workbook(destino)['Clientes']
    cabecera = [c.value for c in hoja[1]]
    assert cabecera[1] == 'Cliente' and hoja.cell(2, 2).value == 'C1'


# --------------------------------------------------------------- 028:RF-28
def _curvas_coincidentes(rng):
    """Dos alimentadores y una central en el segundo, sorteados; un pico real y una maniobra."""
    t0 = datetime(2026, 9, 1)
    n = rng.randint(200, 400)
    fechas = [t0 + timedelta(minutes=15 * i) for i in range(n)]
    pico = rng.randrange(10, n - 10)
    maniobra = rng.choice([i for i in range(10, n - 10) if abs(i - pico) > 4])
    hora = range(pico - 3, pico + 1)      # 004:RF-112: el pico real dura una hora y termina en ``pico``
    a, cab, gen, lle, sal = [], [], [], [], []
    for i, t in enumerate(fechas):
        kw_a = rng.uniform(900, 1000) + (300 if i in hora else 0)
        g = rng.uniform(4900, 5000)
        s = rng.uniform(4000, 4100) + (300 if i in hora else 0)
        ll = g - s
        arriba = rng.uniform(190, 210)
        c = arriba - ll
        if i == maniobra:   # un solo registro con la cabecera disparada: no es demanda
            c += 9000
        a.append((t, kw_a, 10.0))
        cab.append((t, c, 10.0))
        gen.append((t, g, 0.0))
        lle.append((t, ll, 0.0))
        sal.append((t, s, 0.0))
    return fechas, pico, maniobra, a, cab, gen, lle, sal


def test_instante_coincidente_con_central_descarta_la_maniobra():
    """028:RF-28 — la mayor suma con las zonas de la central; el registro de maniobra no cuenta."""
    rng = random.Random(SEMILLA)
    for _ in range(10):
        fechas, pico, maniobra, a, cab, gen, lle, sal = _curvas_coincidentes(rng)
        r = dm.instante_coincidente({'A': a, 'B': cab}, {'B': (gen, lle, sal)})
        assert r['fecha'] == fechas[pico] and r['fecha'] != fechas[maniobra], SEMILLA
        assert r['descartados'] >= 1 and set(r['por_alimentador']) == {'A', 'B'}, SEMILLA
        assert r['total_kw'] == pytest.approx(sum(r['por_alimentador'].values())), SEMILLA


def test_instante_coincidente_no_es_la_maxima_de_cada_uno():
    """028:RF-28 — sin central, la mayor suma aunque ninguno marque ahí su propia máxima."""
    t0 = datetime(2026, 9, 1)
    # Registros horarios: la hora es el registro (004:RF-112); aquí se mira otra cosa.
    fechas = [t0 + timedelta(hours=i) for i in range(5)]
    a = [(t, kw, None) for t, kw in zip(fechas, (10.0, 90.0, 60.0, 10.0, 10.0))]
    b = [(t, kw, None) for t, kw in zip(fechas, (10.0, 10.0, 60.0, 90.0, 10.0))]
    r = dm.instante_coincidente({'A': a, 'B': b}, {})
    assert r['fecha'] == fechas[2] and r['total_kw'] == pytest.approx(120.0)


def test_instante_coincidente_respeta_el_mes_y_avisa_si_la_central_no_cuadra():
    """028:RF-28 — solo el mes pedido; con el balance roto, ese alimentador va por su cabecera."""
    rng = random.Random(SEMILLA)
    fechas, _p, _m, a, cab, gen, lle, sal = _curvas_coincidentes(rng)
    rotas = [(t, kw + rng.uniform(4000, 9000), q) for t, kw, q in sal]
    r = dm.instante_coincidente({'A': a, 'B': cab}, {'B': (gen, lle, rotas)})
    assert r['avisos'] and 'B' in r['avisos'][0], SEMILLA
    otro = dm.instante_coincidente({'A': a, 'B': cab}, {}, periodo='2030-01')
    assert otro['fecha'] is None and otro['avisos'], SEMILLA


def test_sesenta_kv_la_mayor_suma_coincidente_no_la_de_cada_barra():
    """028:RF-31 — la mayor suma de las barras, con sus transformadores, aunque ninguna marque ahí su máxima."""
    t0 = datetime(2026, 9, 1)
    # Registros horarios: la hora es el registro (004:RF-112); aquí se mira otra cosa.
    f = [t0 + timedelta(hours=i) for i in range(5)]
    curva = lambda *kw: [(t, k, None) for t, k in zip(f, kw)]
    r = dm.instante_de_barras_de_alta({'SET A': [curva(10, 90, 60, 10, 10)],
                                       'SET B': [curva(5, 5, 30, 45, 5), curva(5, 5, 30, 45, 5)]})
    assert r['fecha'] == f[2] and r['total_kw'] == pytest.approx(120.0)
    assert dm.instante_de_barras_de_alta({'SET A': [curva(1, 2, 3, 4, 5)]}, periodo='2030-01') is None
    assert dm.instante_de_barras_de_alta({}) is None


def test_instante_coincidente_con_el_periodo_de_un_anio_entero():
    """028:RF-28 — «Todo 2026» es un periodo válido: comparado con «AAAA-MM», no quedaba ninguna fecha."""
    t0 = datetime(2026, 9, 1)
    f = [t0 + timedelta(minutes=15 * i) for i in range(3)]
    curva = lambda *kw: [(t, k, None) for t, k in zip(f, kw)]
    cabeceras = {'A': curva(1, 9, 2), 'B': curva(1, 9, 2)}
    assert dm.instante_coincidente(cabeceras, {}, '2026')['fecha'] == f[1]
    assert dm.instante_coincidente(cabeceras, {}, '2026-09')['fecha'] == f[1]
    assert dm.instante_coincidente(cabeceras, {}, '2025')['fecha'] is None


def test_sistema_con_centrales_coincidentes_en_el_instante():
    """028:RF-36 — la central suma lo que genera a esa hora y cambia el instante; su hueco no descarta la fecha."""
    t0 = datetime(2026, 7, 1)
    f = [t0 + timedelta(minutes=15 * i) for i in range(3)]
    curva = lambda *kw: [(t, k, None) for t, k in zip(f, kw) if k is not None]
    assert dm.instante_de_barras_de_alta({'A': [curva(50, 40, 10)]})['fecha'] == f[0]
    r = dm.instante_de_barras_de_alta({'A': [curva(50, 40, 10)]}, centrales=[curva(0, 30, None)])
    assert r['fecha'] == f[1] and r['total_kw'] == pytest.approx(70.0)
    # El consumo propio de la central (negativo) no resta demanda.
    r = dm.instante_de_barras_de_alta({'A': [curva(50, 40, 10)]}, centrales=[curva(-5, None, 1)])
    assert r['fecha'] == f[0] and r['total_kw'] == pytest.approx(50.0)


def test_balance_de_la_lt_sin_contar_dos_veces():
    """028:RF-34 — llegadas menos barras y clientes: la entrada del sistema no se suma entera; sin registro, no se usa."""
    t0 = datetime(2026, 7, 1)
    f = [t0 + timedelta(minutes=15 * i) for i in range(3)]
    curva = lambda *kw: [(t, k, None) for t, k in zip(f, kw) if k is not None]
    salida = dm.curva_de_balance([curva(60, 70, 80), curva(40, 30, 20)], [curva(90, 90, None), curva(4, 6, 8)])
    assert salida == [(f[0], 6, None), (f[1], 4, None)]
    assert dm.curva_de_balance([], [curva(1, 1, 1)]) == []


def test_lt_de_cualquier_empresa_por_su_sufijo_y_su_set(tmp_path):
    """028:RF-33, 028:RF-35, 028:RF-37 — «_L» llega y «_S» sale; la misma línea por sus dos extremos no es salida."""
    import openpyxl
    from convertersmartgrid.dominio.estructura import AlimentadorEstructura, Estructura, SetElectrica

    ruta = tmp_path / 'm.xlsx'
    wb = openpyxl.Workbook()
    for fila in (['codigo alimentador', 'Medidor', 'Nivel Tension', 'SET'],
                 ['L-1_S', 'L-1', 60, 'LTSETXY_S'], ['L-1_L', 'L-1', 60, 'LTSETXY_L'], ['L-2_L', 'L-2', 60, 'LTSETXY_L'],
                 ['L-3_S', 'L-3', 60, 'LTSET 8_S'], ['L-4', 'L-4', 60, ''], ['L-5_L', 'L-5', 220, 'LTSETXY_L'],
                 ['Barra60KV', 'B-AB6', 60, 'SET 8'], ['XY101', 'XY101', 10, 'SET 9']):
        wb.active.append(fila)
    wb.save(ruta)
    lineas = dm.leer_medidores_de_linea(ruta)
    assert [(x.medidor, x.sentido, x.set_texto) for x in lineas] == [
        ('L-1', 'S', 'LTSETXY'), ('L-1', 'L', 'LTSETXY'), ('L-2', 'L', 'LTSETXY'), ('L-3', 'S', 'LTSET 8')]
    sets = {'SET 9': SetElectrica('SET 9', '', 'Z', ('XY',), ('CLI',)), 'SET 8': SetElectrica('SET 8', '', 'Z', ('AB',))}
    alim = {'XY101': AlimentadorEstructura('XY101', 'SET 9', ''), 'AB101': AlimentadorEstructura('AB101', 'SET 8', '')}
    e = Estructura(['Z'], sets, alim, {}, {})
    alta = dm.BarraMedida('SET 8 60 kV', 'SET 8', 60.0, medidores=['B-AB6'], alta=True)
    balances, avisos = dm.balances_de_linea(e, lineas, [alta], ['XY101', 'AB101'])
    assert avisos == [] and len(balances) == 1
    b = balances[0]
    assert (b.set_codigo, b.llegadas, b.salidas, b.clientes, b.alimentadores) == (
        'SET 9', ['L-1', 'L-2'], [], ['CLI'], ['XY101'])


def test_dos_set_sin_salidas_no_se_pueden_repartir():
    """028:RF-37 — lo dice y no fijan el instante."""
    from convertersmartgrid.dominio.estructura import AlimentadorEstructura, Estructura, SetElectrica

    sets = {'SET 1': SetElectrica('SET 1', '', 'Z', ('AA',)), 'SET 2': SetElectrica('SET 2', '', 'Z', ('BB',))}
    alim = {'AA1': AlimentadorEstructura('AA1', 'SET 1', ''), 'BB1': AlimentadorEstructura('BB1', 'SET 2', '')}
    e = Estructura(['Z'], sets, alim, {}, {})
    lineas = [dm.MedidorLinea('L-1', 60.0, 'LTSET 1', 'L'), dm.MedidorLinea('L-2', 60.0, 'LTSET 2', 'L')]
    balances, avisos = dm.balances_de_linea(e, lineas, [], ['AA1', 'BB1'])
    assert balances == [] and 'no fijan el instante' in avisos[0]


def test_sin_medida_en_el_instante_busca_en_el_mes_y_solo_entonces():
    """028:RF-38 — sin dato, el mes de la máxima; si tampoco, su periodo; el que sí tiene no se toca; sin nada, lo dice."""
    t = datetime(2026, 4, 10, 12)
    m = dm.MaximaCabecera
    res = [m('M1', 'BIEN', fecha='2026-04-10 12:00:00', kw=10.0), m('M2', 'SIN', error='sin registro'),
           m('M3', 'CERO', fecha='2026-04-10 12:00:00', kw=0.0), m('M4', 'NADA', error='sin registro'),
           m('C', 'Central X', error='sin registro')]
    pedidos = []
    datos = {'2026-04': {'M2': (5.0, '2026-04-02 09:00:00')}, '2026': {'M3': (7.0, '2026-08-01 10:00:00')}}

    def buscar(pares, donde):
        pedidos.append((donde, [x for _a, x in pares]))
        return [m(x, a, fecha=datos[donde][x][1], kw=datos[donde][x][0]) if x in datos[donde] else m(x, a, error='no')
                for a, x in pares]

    salen, avisos = dm.completar_sin_medida(res, t, '2026', buscar)
    assert pedidos == [('2026-04', ['M2', 'M3', 'M4']), ('2026', ['M3', 'M4'])]
    assert [(r.medidor, r.kw) for r in salen[:3]] == [('M1', 10.0), ('M2', 5.0), ('M3', 7.0)]
    assert salen[3].error and salen[4].error
    assert sum('sin medida' in a for a in avisos) == 3 and 'NADA' in avisos[-1]


def test_el_instante_del_sistema_no_cae_en_una_transferencia_de_carga():
    """028:RF-39 — el registro con un alimentador fuera de lo normal no fija el instante; lo plano no dice nada."""
    t0 = datetime(2026, 4, 1)
    # Registros horarios: la hora es el registro (004:RF-112); aquí se mira otra cosa.
    f = [t0 + timedelta(hours=i) for i in range(40)]
    normal = [(t, 100.0 + i % 5, None) for i, t in enumerate(f)]
    con_transferencia = [(t, 3000.0 if i == 7 else 50.0 + i % 5, None) for i, t in enumerate(f)]
    plano = [(t, 0.0, None) for t in f]
    malos = dm.registros_de_maniobra([normal, con_transferencia, plano])
    assert malos == {f[7]}
    barra = [(t, 3000.0 if i == 7 else 100.0 + i, None) for i, t in enumerate(f)]
    assert dm.instante_de_barras_de_alta({'A': [barra]})['fecha'] == f[7]
    r = dm.instante_de_barras_de_alta({'A': [barra]}, maniobras=malos)
    assert r['fecha'] == f[39] and r['descartados'] == 1
    # Si todos fueran maniobra, no se filtra: nunca se queda sin instante.
    assert dm.instante_de_barras_de_alta({'A': [barra]}, maniobras=set(f))['fecha'] == f[7]


def test_sesenta_kv_un_medidor_con_huecos_no_descarta_las_demas_fechas():
    """028:RF-31 — caso de Chincha: una barra casi muerta, con pocos registros, no fija el instante."""
    t0 = datetime(2026, 7, 1)
    # Registros horarios: la hora es el registro (004:RF-112); aquí se mira otra cosa.
    f = [t0 + timedelta(hours=i) for i in range(5)]
    curva = lambda *kw: [(t, k, None) for t, k in zip(f, kw) if k is not None]
    r = dm.instante_de_barras_de_alta({'SET A': [curva(10, 90, 20, 30, 10)],
                                       'SET QHN': [curva(None, None, None, 8, 8)]})
    assert r['fecha'] == f[1] and r['total_kw'] == pytest.approx(90.0)


def test_los_clientes_de_alta_vienen_del_perfil_local():
    """028:RF-35 — el repositorio es público: los nombres van en el perfil local, no en la estructura."""
    from convertersmartgrid.dominio.estructura import estructura_de_perfil

    datos = {'zonales': [{'nombre': 'Z', 'sets': [{'codigo': 'SET 1', 'nombre': 'N', 'siglas': ['A'],
                                                   'alimentadores': [{'codigo': 'A1', 'sistema': 'S'}]}]}]}
    e = estructura_de_perfil({'estructura': datos, 'clientes_alta_por_set': {'SET 1': ['Cliente X']}})
    assert e.sets['SET 1'].clientes_alta == ('Cliente X',)
    assert estructura_de_perfil({'estructura': datos}).sets['SET 1'].clientes_alta == ()


# --------------------------------------------------------------------------- MEJ10-FIJAS (orden del 20-11)
def _libro_fm(path: Path, mes: int, dias: tuple[int, ...], clientes: dict[str, tuple[float, str, float]]) -> Path:
    """Un libro de clientes ficticio de un mes: por cliente (FM, medidor, EA de cada registro, ya con su FM)."""
    maestro = [['numero_suministro', 'nombre_hoja_exportacion', 'fm', 'numero_identificador']]
    hojas: dict[str, list[list]] = {}
    resumen = [['SUMINISTRO', 'EA_TOTAL', 'ERI_TOTAL', 'POT_MAX']]
    for codigo, (fm, medidor, ea) in clientes.items():
        maestro.append([codigo, f'c{codigo}', fm, medidor])
        filas = [['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'POT']]
        for d in dias:
            for k in range(4):
                filas.append([codigo, f'{d:02d}/{mes:02d}/2026', f'{k:02d}:00', ea, ea / 4, ea * 4])
        hojas[f'c{codigo}'] = filas
        resumen.append([codigo, ea * 4 * len(dias), ea * len(dias), ea * 4])
    return _libro(path, {'Resumen': resumen, 'maestro_lib': maestro, **hojas})


def test_004_rf111_fm_cambiado_con_el_salto_de_su_energia(tmp_path):
    """004:RF-111 — el FM de un cliente pasa de 30 a 100 con el cambio de medidor y su energía del primer día salta en
    esa razón: aviso FM_CAMBIADO con las dos cifras y el factor del FM anterior (0,3). Si el FM cambia y la energía no
    salta, o el FM no cambia, nada. Hoy no se compara."""
    fm_cambiados = getattr(dm, 'fm_cambiados', None)
    assert fm_cambiados is not None, '004:RF-111: no hay comparación del FM entre meses'
    sep = _libro_fm(tmp_path / 'sep.xlsx', 9, (29, 30), {
        '900001': (30.0, 'MX-1', 10.0), '900002': (30.0, 'MX-3', 10.0), '900003': (50.0, 'MX-5', 10.0)})
    octu = _libro_fm(tmp_path / 'oct.xlsx', 10, (1, 2), {
        '900001': (100.0, 'MX-2', 10.0 * 100 / 30), '900002': (100.0, 'MX-4', 10.0), '900003': (50.0, 'MX-5', 10.0)})
    (aviso,) = fm_cambiados(octu, sep, '2026-10', '2026-09')
    assert aviso['codigo'] == '900001' and aviso['aviso'] == 'FM_CAMBIADO'
    assert (aviso['fm_anterior'], aviso['fm_actual']) == (30.0, 100.0)
    assert (aviso['medidor_anterior'], aviso['medidor_actual']) == ('MX-1', 'MX-2')
    assert aviso['factor_propuesto'] == pytest.approx(0.3) and aviso['salto_energia'] == pytest.approx(100 / 30)
    assert (aviso['dia_anterior'], aviso['dia']) == ('2026-09-30', '2026-10-01')
    assert 'FM_CAMBIADO' in aviso['texto'] and '900001' in aviso['texto']
    assert fm_cambiados(octu, sep, '2026-10', '2026-09', ['900003']) == [], 'solo los pedidos'
    assert dm.factores_de_medidor(octu)['900001'] == {'codigo': '900001', 'fm': 100.0, 'medidor': 'MX-2'}


def test_039_rf23_correccion_fechada_del_factor_de_un_medidor():
    """039:RF-23 — la corrección vale desde su mes (y hasta el suyo, si lo tiene); la última registrada manda; se
    aplica a EA, ERI, POT y al registro del cliente, sin tocar nada más."""
    vigente = getattr(dm, 'correccion_vigente', None)
    aplicar = getattr(dm, 'aplicar_correccion', None)
    assert vigente is not None and aplicar is not None, '039:RF-23: no hay correcciones del factor del medidor'
    regs = [{'codigo': '900001', 'factor': 0.5, 'desde': '2026-08'},
            {'codigo': '900001', 'factor': 0.3, 'desde': '2026-10'},
            {'codigo': '900002', 'factor': 2.0, 'desde': '2026-01', 'hasta': '2026-03'}]
    assert vigente(regs, '900001', '2026-09')['factor'] == 0.5
    assert vigente(regs, ' 900001 ', '2026-11')['factor'] == 0.3
    assert vigente(regs, '900001', '2026-07') is None and vigente(regs, '900002', '2026-04') is None
    assert vigente(regs, '900001', None) is None
    c = dm.ClienteImportante('900001', 1, ea=408566.0, eri=10.0, pot=2492.0, p_registro_kw=1806.5,
                             q_registro_kvar=965.6)
    assert aplicar(c, regs[1]) == 0.3
    assert c.p_registro_kw == pytest.approx(541.95) and c.q_registro_kvar == pytest.approx(289.68)
    assert c.ea == pytest.approx(122569.8) and c.pot == pytest.approx(747.6) and c.sed == ''
    assert aplicar(c, None) is None


def test_la_correccion_del_medidor_de_cabecera_divide_y_toma_el_valor_absoluto(tmp_path):
    """039:RF-26 — el 26-11, LL203 (L-LL123) daba 31 078 kW de máxima en una cabecera de media tensión: el medidor
    registraba diez veces de más y con signo cambiado. La corrección del operador (factor 0,1 y valor absoluto, desde un
    mes) se aplica a P, Q y S antes de buscar la máxima, sin tocar el libro, y se dice; otro medidor no cambia."""
    inicio = datetime(2026, 8, 1)
    filas = [['Local Time', 'kW tot', 'kVAR tot', 'kVA tot']]
    for i in range(16):
        kw = -31078.0 if 4 <= i < 8 else -12000.0
        filas.append([inicio + timedelta(minutes=15 * i), kw, -8327.0, (kw ** 2 + 8327.0 ** 2) ** 0.5])
    _libro(tmp_path / 'c.xlsx', {'L-LL123': filas, 'L-OTRO': filas})
    assert hasattr(dm, 'aplicar_correcciones_cabecera'), 'falta 039:RF-26: la corrección del medidor de cabecera'
    correccion = {'medidor': 'L-LL123', 'factor': 0.1, 'absoluto': True, 'desde': '2026-08', 'motivo': 'x10'}
    corregida, otra = dm.maximas([tmp_path / 'c.xlsx'], [('LL203', 'L-LL123'), ('X', 'L-OTRO')],
                                 correcciones=[correccion])
    assert corregida.kw == pytest.approx(3107.8) and corregida.kvar == pytest.approx(832.7)
    assert any('factor 0.1' in a and 'valor absoluto' in a for a in corregida.avisos), corregida.avisos
    assert otra.kw < 0, 'la corrección es de su medidor'
    antes = dm.maximas([tmp_path / 'c.xlsx'], [('LL203', 'L-LL123')])[0]
    assert antes.kw < 0, 'sin corrección, el libro tal cual'
    tarde = dict(correccion, desde='2026-09')
    assert dm.maximas([tmp_path / 'c.xlsx'], [('LL203', 'L-LL123')], correcciones=[tarde])[0].kw < 0, 'desde su mes'


def test_la_hoja_de_kvar_de_otro_medidor_pedido_no_da_fila_de_error(tmp_path):
    """004:RF-45 — el 26-11, el libro de medidores da para IN111 «IN111_V18 Y IN111_V19»: V18 trae el kW y V19 solo el
    kVAR del mismo medidor, que V18 ya toma (RF-44). V19 salía como fila roja «sin columna de kW»; se junta con V18 y se
    dice. Una hoja sin kW que nadie usa sigue diciendo que le falta el kW."""
    inicio = datetime(2026, 1, 1)
    fechas = [inicio + timedelta(minutes=15 * i) for i in range(12)]
    kw = [6000.0 + (500.0 if 4 <= i < 8 else 0.0) for i in range(12)]
    _libro(tmp_path / 'c.xlsx', {
        'IN111_V18': [['Local Time', 'kW tot']] + [[f, k] for f, k in zip(fechas, kw)],
        'IN111_V19': [['Local Time', 'kVAR tot']] + [[f, 600.0] for f in fechas],
        'IN111_V20': [['Local Time', 'kVA tot']] + [[f, (k * k + 360000.0) ** 0.5] for f, k in zip(fechas, kw)],
        'SOLO_Q': [['Local Time', 'kVAR tot']] + [[f, 1.0] for f in fechas]})
    res = dm.maximas([tmp_path / 'c.xlsx'], [('IN111', 'IN111_V18'), ('IN111', 'IN111_V19')])
    assert [r.medidor for r in res] == ['IN111_V18'], [(r.medidor, r.error) for r in res]
    assert res[0].error is None and res[0].kvar == pytest.approx(600.0)
    assert any('IN111_V19' in a and 'ya incluid' in a for a in res[0].avisos), res[0].avisos
    (solo,) = dm.maximas([tmp_path / 'c.xlsx'], [('X', 'SOLO_Q')])
    assert solo.error and 'kW' in solo.error


def test_021_rf78_sin_tension_en_su_hoja_toma_la_de_la_barra_de_su_set():
    """021:RF-78 (26-11) — LL202 (L-LL122) y LL203 salían con V (kV) y V (pu) en «—»: la hoja del alimentador no trae
    tensión. El operador: «se deben extraer las tensiones de barra de 10 kV o 22,9 kV según corresponde de su SET». Sin
    tensión propia, la de los medidores de la barra de su SET y su nivel en el mismo registro de la máxima; la que trae la
    suya no cambia; sin medidor de barra con tensión en ese registro, se dice."""
    from datetime import datetime as dt

    assert hasattr(dm, 'tension_de_su_barra'), 'falta 021:RF-78 en el ámbito de alimentadores'
    fecha = dt(2026, 1, 9, 20, 30)
    sin = dm.MaximaCabecera(medidor='L-LL122', alimentador='LL202', fecha='2026-01-09 20:30:00', kw=9296.0)
    con = dm.MaximaCabecera(medidor='L-X', alimentador='X1', fecha='2026-01-09 20:30:00', kw=10.0, tension=10.1,
                            tension_kv=10.1, tension_pu=1.01)
    otro = dm.MaximaCabecera(medidor='L-Y', alimentador='Y1', fecha='2026-01-09 20:30:00', kw=10.0)
    b1 = dm.MaximaCabecera(medidor='B-LL1', alimentador='SET 41 22.9 kV')
    b1.tensiones = {fecha: (23.2, 'V ab')}
    barras = [type('B', (), {'clave': 'SET 41 22.9 kV', 'kv': 22.9, 'medidores': ['B-LL1'],
                             'alimentadores': ['LL202', 'X1']})(),
              type('B', (), {'clave': 'SET 9 10 kV', 'kv': 10.0, 'medidores': ['B-Y'], 'alimentadores': ['Y1']})()]
    dm.tension_de_su_barra([sin, con, otro], barras, {('SET 41 22.9 kV', 'B-LL1'): b1})
    assert sin.tension_kv == pytest.approx(23.2) and sin.tension_pu == pytest.approx(23.2 / 22.9)
    assert 'SET 41 22.9 kV' in sin.tension_columna and 'B-LL1' in sin.tension_columna
    # 021:RF-96 enmienda el «no cambia» del 26-11: la que trae su tensión también toma la de su barra.
    assert con.tension_kv == pytest.approx(23.2) and 'B-LL1' in con.tension_columna
    assert otro.tension_kv is None and 'SET 9 10 kV' in (otro.tension_aviso or '')


def test_021_rf96_la_fuente_lleva_la_tension_de_su_barra_aunque_el_alimentador_mida_la_suya():
    """021:RF-96 — CA101 (Chincha, 25-03-2026 10:45): la fuente tomó 10,527 kV de L-CA131; el usuario: «en ese instante
    debe ser la tensión de barra a la fuente; no se debe improvisar». La barra de 10 kV de la SET 21 (B-CA1T1 y CAB1T2)
    da la media de los dos en ese registro; sin lectura de la barra en ese registro, se queda la del alimentador."""
    from datetime import datetime as dt

    fecha = dt(2026, 3, 25, 10, 45)
    ca101 = dm.MaximaCabecera(medidor='L-CA131', alimentador='CA101', fecha='2026-03-25 10:45:00', kw=5892.0,
                              tension=10.527, tension_kv=10.527, tension_pu=1.0527)
    sin_barra = dm.MaximaCabecera(medidor='L-CA134', alimentador='CA104', fecha='2026-03-26 10:45:00', kw=1163.0,
                                  tension=10.563, tension_kv=10.563, tension_pu=1.0563)
    t1 = dm.MaximaCabecera(medidor='B-CA1T1', alimentador='SET 21 10 kV')
    t1.tensiones = {fecha: (10.553, 'Vll')}
    t2 = dm.MaximaCabecera(medidor='CAB1T2', alimentador='SET 21 10 kV')
    t2.tensiones = {fecha: (10.396, 'Vll avg mean')}
    barras = [type('B', (), {'clave': 'SET 21 10 kV', 'kv': 10.0, 'medidores': ['B-CA1T1', 'CAB1T2'],
                             'alimentadores': ['CA101', 'CA104']})()]
    dm.tension_de_su_barra([ca101, sin_barra], barras,
                           {('SET 21 10 kV', 'B-CA1T1'): t1, ('SET 21 10 kV', 'CAB1T2'): t2})
    assert ca101.tension_kv == pytest.approx((10.553 + 10.396) / 2)
    assert ca101.tension_pu == pytest.approx((10.553 + 10.396) / 20)
    assert 'SET 21 10 kV' in ca101.tension_columna and 'CAB1T2' in ca101.tension_columna
    assert (sin_barra.tension_kv, sin_barra.tension_aviso) == (10.563, None), 'sin lectura de la barra, la suya'


def test_021_rf97_el_medidor_de_barra_sin_carga_no_entra_en_su_tension():
    """021:RF-97 — SET 21 (Chincha): T1 (B-CA1T1) va con 0 kW y 0 A todo 2026 y marca 10,553 kV el 25-03 a las 10:45; T2
    (CAB1T2) lleva la barra, 8 694 kW, con 10,396 kV. El usuario: «revisa profundamente los libros, no estés inventando».
    Con un medidor con carga en ese registro, solo entran los que la llevan; si ninguno la lleva, la media de todos."""
    from datetime import datetime as dt

    fecha = dt(2026, 3, 25, 10, 45)
    t1 = dm.MaximaCabecera(medidor='B-CA1T1', alimentador='SET 21 10 kV')
    t1.tensiones, t1.curva = {fecha: (10.553, 'Vll')}, [(fecha, 0.0, 0.0)]
    t2 = dm.MaximaCabecera(medidor='CAB1T2', alimentador='SET 21 10 kV')
    t2.tensiones, t2.curva = {fecha: (10.396, 'Vll avg mean')}, [(fecha, 8694.5, 314.9)]
    t = dm.tension_de_barra([t1, t2], fecha, 10.0)
    assert t['tension_kv'] == pytest.approx(10.396) and t['tension_medidores'] == ['CAB1T2']
    assert any('B-CA1T1' in a and 'sin carga' in a for a in t['tension_avisos'])
    t2.curva = [(fecha, 0.0, 0.0)]
    assert dm.tension_de_barra([t1, t2], fecha, 10.0)['tension_kv'] == pytest.approx((10.553 + 10.396) / 2)


def test_039_rf27_el_alimentador_que_mide_mas_que_su_barra_lleva_la_escala_propuesta():
    """039:RF-27 — LL202 (L-LL122) daba 9 296 kW con la barra de 22,9 kV de Llipata (B-LL2T1) en 3 139 kW: su hoja estaba
    en décimas de kW. Se avisa y se propone 0,1 con valor absoluto desde el mes de su máxima; el que cabe no cambia, y una
    barra sin lectura no da nada que comparar."""
    from types import SimpleNamespace

    assert hasattr(dm, 'escala_frente_a_su_barra'), 'falta 039:RF-27: comparar el alimentador con su barra'
    barra = SimpleNamespace(clave='B-LL2', kv=22.9, medidores=['B-LL2T1'], alimentadores=['LL202', 'LL204'])
    de_barra = {('B-LL2', 'B-LL2T1'): dm.MaximaCabecera(medidor='B-LL2T1', alimentador='B-LL2', kw=3139.0,
                                                        fecha='2026-01-09 20:30:00')}
    ll202 = dm.MaximaCabecera(medidor='L-LL122', alimentador='LL202', kw=9296.0, fecha='2026-01-09 20:30:00')
    ll204 = dm.MaximaCabecera(medidor='L-LL124', alimentador='LL204', kw=333.0, fecha='2026-01-09 20:30:00')
    lejos = dm.MaximaCabecera(medidor='L-X', alimentador='LL204', kw=-250000.0, fecha='2026-02-01 10:00:00')
    dm.escala_frente_a_su_barra([ll202, ll204, lejos], [barra], de_barra)
    assert ll202.escala_propuesta == {'factor': 0.1, 'absoluto': True, 'barra': 'B-LL2', 'barra_kw': 3139.0,
                                      'medidores_barra': ['B-LL2T1'], 'desde': '', 'kw_corregido': 929.6}, '039:RF-49: toda la hoja'
    assert any('otra unidad' in a and 'factor 0.1' in a for a in ll202.avisos), ll202.avisos
    assert ll204.escala_propuesta is None and not ll204.avisos
    assert lejos.escala_propuesta['factor'] == 0.01, 'la mayor escala con la que cabe'
    sin_lectura = dm.MaximaCabecera(medidor='L-LL122', alimentador='LL202', kw=9296.0, fecha='2026-01-09 20:30:00')
    dm.escala_frente_a_su_barra([sin_lectura], [barra], {})
    assert sin_lectura.escala_propuesta is None


def test_039_rf65_la_barra_se_compara_en_el_mismo_registro_que_la_maxima():
    """039:RF-65 — Pisco (2026-12-18): AL209 medía 10 682 kW y su barra 10 662 en ese registro, pero la máxima de la barra
    venía filtrada (9 115 kW) y su hoja se dio por décimas de kW. Una hoja en otra unidad se sigue viendo igual."""
    from datetime import datetime
    from types import SimpleNamespace

    t = datetime(2026, 11, 26, 14, 45)
    barra = SimpleNamespace(clave='B', kv=22.9, medidores=['B1', 'B2'], alimentadores=['A', 'C'])
    de_barra = {('B', m): dm.MaximaCabecera(medidor=m, alimentador='B', kw=kw, fecha='2026-11-20 10:00:00',
                                            curva=[(datetime(2026, 11, 26, 14, 30), 1.0, 0.0), (t, en, 0.0)])
                for m, kw, en in (('B1', 9000.0, 10500.0), ('B2', 115.0, 162.0))}
    bien = dm.MaximaCabecera(medidor='L-A', alimentador='A', kw=10682.0, fecha='2026-11-26 14:45:00')
    mal = dm.MaximaCabecera(medidor='L-C', alimentador='C', kw=31078.0, fecha='2026-11-26 14:45:00')
    dm.escala_frente_a_su_barra([bien, mal], [barra], de_barra)
    assert bien.escala_propuesta is None and not bien.avisos
    assert mal.escala_propuesta['factor'] == 0.1


def test_039_rf43_el_balance_con_sus_sed_prueba_la_escala_sin_barra():
    """039:RF-43 — Nasca, 2026-12-03: L-LL121 (LL101) llevaba de media 12 314 kW con 4 335 kVA de SED (284 %), sin barra que
    lo delatara. La media de un periodo no puede pasar la potencia instalada: la escala es la mayor que la deja creíble; la
    de la barra (RF-27) va primero; la que cuadra no da nada, y sin barra solo se prueba ×0,1."""
    ll101 = dm.MaximaCabecera(medidor='L-LL121', alimentador='LL101', kw=18000.0, fecha='2026-07-24 19:15:00')
    ll101.promedio_kw = 12314.0
    p = dm.escala_por_balance(ll101, 4335.0)
    assert p['balance'] == 'kva' and p['factor'] == 0.1 and p['absoluto'] is True and p['kw_corregido'] == 1800.0
    assert p['utilizacion'] == pytest.approx(12314 / 4335, abs=1e-3)
    sano = dm.MaximaCabecera(medidor='L-LL124', alimentador='LL204', kw=4100.0, fecha='2026-07-24 19:15:00')
    sano.promedio_kw = 3112.0
    assert dm.escala_por_balance(sano, 4048.0) is None, 'el 77 % de sus SED cuadra'
    assert dm.escala_por_balance(ll101, None) is None, 'sin potencia instalada no hay balance que lo pruebe'
    enorme = dm.MaximaCabecera(medidor='L-X', alimentador='X', kw=9e9, fecha='2026-07-24 19:15:00')
    enorme.promedio_kw = 9e9
    # Más allá de una décima es la red la que falta (022:RF-55, RF-96), no la unidad: el balance no corrige.
    assert dm.escala_por_balance(enorme, 100.0) is None
    ll202 = dm.MaximaCabecera(medidor='L-LL122', alimentador='LL202', kw=9296.0, fecha='2026-01-09 20:30:00')
    ll202.escala_propuesta = {'factor': 0.1, 'absoluto': True, 'barra': 'B-LL2', 'barra_kw': 3139.0, 'desde': '2026-01'}
    ll202.promedio_kw = 1.0
    assert dm.escala_por_balance(ll202, 1e6) == {**ll202.escala_propuesta, 'balance': 'barra'}, 'la barra primero'


def test_039_rf43_la_maxima_registra_la_correccion_antes_de_calibrar_y_no_corrige_dos_veces(monkeypatch):
    """039:RF-43 — el flujo de la máxima registra la escala que prueba el balance, como la del operador (RF-26 y RF-39), y
    lo dice; el medidor que ya tiene una corrección y sigue sin cuadrar no se corrige encima: se avisa."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    registradas: list[tuple] = []
    vigentes = [{'medidor': 'L-LL123', 'factor': 0.1, 'absoluto': True}]
    monkeypatch.setattr(services, 'correcciones_vigentes', lambda ws, lista: list(vigentes))
    monkeypatch.setattr(services, 'registrar_correccion_cabecera',
                        lambda ws, m, f, a, desde='', motivo='': registradas.append((m, f, a, desde, motivo)))
    log: list[str] = []
    ctx = SimpleNamespace(log=log.append)
    ll101 = dm.MaximaCabecera(medidor='L-LL121', alimentador='LL101', kw=18000.0, fecha='2026-07-24 19:15:00')
    ll101.promedio_kw = 12314.0
    ll203 = dm.MaximaCabecera(medidor='L-LL123', alimentador='LL203', kw=9000.0, fecha='2026-07-24 19:15:00')
    ll203.promedio_kw = 8000.0
    ll204 = dm.MaximaCabecera(medidor='L-LL124', alimentador='LL204', kw=4100.0, fecha='2026-07-24 19:15:00')
    ll204.promedio_kw = 3112.0
    central = dm.MaximaCabecera(medidor='G-1', alimentador='Central NA205', kw=1e6, fecha='2026-07-24 19:15:00')
    central.promedio_kw = 1e6
    kva = {'LL101': 4335.0, 'LL203': 3000.0, 'LL204': 4048.0}
    hecho = services._corregir_por_balance(None, ctx, [ll101, ll203, ll204, central], kva_de=kva.get)
    assert hecho == ['L-LL121']
    assert registradas[0][:4] == ('L-LL121', 0.1, True, '') and 'automática por balance' in registradas[0][4]
    assert any('L-LL121' in t and 'factor 0.1' in t for t in log), log
    assert any('ya tiene una corrección' in a for a in ll203.avisos), 'no se corrige dos veces'
    assert ll203.balance_imposible and 'no se calibra' in ll203.balance_imposible, '039:RF-50: no se calibra con ella'
    assert ll101.balance_imposible is None and ll204.balance_imposible is None
    assert not ll204.avisos and not central.avisos


def test_039_rf43_sin_fuente_los_kva_salen_del_dgs_del_proyecto_una_vez(monkeypatch):
    """039:RF-43 — Nasca (2026-12-03): el trabajo de la máxima no tenía la fuente y LL101 pasó sin balance. Sin kVA de la
    entrada, los del DGS del proyecto, leídos una sola vez; con la entrada, la entrada; sin proyecto, nada."""
    from convertersmartgrid.presentacion.web import services

    lecturas: list[str] = []
    entrada = {'NA101': {'S1': 100.0, 'S2': 150.0}}
    monkeypatch.setattr(services, '_kva_de_la_entrada', lambda ws, f: (entrada.get(f, {}), ''))
    monkeypatch.setattr(services, '_kva_por_alimentador_del_dgs',
                        lambda ws, p: lecturas.append(p) or {dm.clave_codigo('LL101'): 4335.0, dm.clave_codigo('NA101'): 1.0})
    kva = services._kva_instalado_de(None, 'P_NASCA')
    assert kva('NA101') == 250.0, 'la entrada manda'
    assert kva('LL101') == 4335.0 and kva('ll-101') == 4335.0 and kva('XX') is None
    assert lecturas == ['P_NASCA'], 'el DGS se lee una vez'
    assert services._kva_instalado_de(None, None)('LL101') is None
def test_039_rf49_la_correccion_que_no_cubre_la_maxima_se_extiende_a_toda_la_hoja(monkeypatch):
    """039:RF-49 — Nasca, 2026-12-04: L-LL124 (LL204) tenía su corrección desde 2026-07 y la máxima propia de 2026 cayó el
    19-06, sin corregir (5 348 kW en vez de ~535). La corrección que no cubre el mes de la máxima se extiende a toda la
    hoja, con su mismo factor, y el medidor se lee otra vez; la que ya la cubre no se toca."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    registradas: list[tuple] = []
    vigentes = [{'medidor': 'L-LL124', 'factor': 0.1, 'absoluto': True, 'desde': '2026-07'}]
    monkeypatch.setattr(services, 'correcciones_vigentes', lambda ws, lista: list(vigentes))
    monkeypatch.setattr(services, 'registrar_correccion_cabecera',
                        lambda ws, m, f, a, desde='', motivo='': registradas.append((m, f, a, desde, motivo)))
    ctx = SimpleNamespace(log=lambda *_: None)
    ll204 = dm.MaximaCabecera(medidor='L-LL124', alimentador='LL204', kw=5348.5, fecha='2026-06-19 19:15:00')
    ll204.promedio_kw = 5000.0
    hecho = services._corregir_por_balance(None, ctx, [ll204], kva_de={'LL204': 1200.0}.get)
    assert hecho == ['L-LL124'] and registradas[0][:4] == ('L-LL124', 0.1, True, '')
    assert 'toda la hoja' in registradas[0][4] and ll204.balance_imposible is None
    # Con la que ya cubre el mes de la máxima y sigue sin cuadrar: no se extiende, se aparta (RF-50).
    registradas.clear()
    vigentes[0]['desde'] = '2026-01'
    otra = dm.MaximaCabecera(medidor='L-LL124', alimentador='LL204', kw=5348.5, fecha='2026-06-19 19:15:00')
    otra.promedio_kw = 5000.0
    assert services._corregir_por_balance(None, ctx, [otra], kva_de={'LL204': 1200.0}.get) == []
    assert not registradas and otra.balance_imposible


def test_039_rf50_la_segunda_pasada_solo_aparta(monkeypatch):
    """039:RF-50 — tras leer lo corregido, la máxima que aún no cuadra no se corrige otra vez sin leerla: se aparta, para que
    no entre al flujo común de los demás."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    registradas: list[tuple] = []
    monkeypatch.setattr(services, 'correcciones_vigentes', lambda ws, lista: [])
    monkeypatch.setattr(services, 'registrar_correccion_cabecera', lambda *a, **k: registradas.append(a))
    ll101 = dm.MaximaCabecera(medidor='L-LL121', alimentador='LL101', kw=18000.0, fecha='2026-07-24 19:15:00')
    ll101.promedio_kw = 12314.0
    hecho = services._corregir_por_balance(None, SimpleNamespace(log=lambda *_: None), [ll101],
                                           kva_de={'LL101': 4335.0}.get, solo_apartar=True)
    assert hecho == [] and not registradas
    assert ll101.balance_imposible and 'no se calibra' in ll101.balance_imposible
    assert ll101.to_dict()['balance_imposible'] == ll101.balance_imposible, 'viaja con la máxima al plan'


def test_039_rf45_la_hora_que_acaba_el_dia_1_a_las_0_es_del_mes_anterior():
    """039:RF-45: LL204 (Nasca, 2026-12-03): la hora que acaba el 01/07 a las 00:00 es del 30 de junio; la máxima de
    julio es la mayor hora entera de julio."""
    from datetime import datetime, timedelta

    from convertersmartgrid.aplicacion.demanda_medida import mayor_sostenida

    t0 = datetime(2026, 6, 30, 22, 0)
    serie = {t0 + timedelta(minutes=15 * k): 100.0 for k in range(16)}
    for k in range(4, 9):                       # 30/06 23:00 a 01/07 00:00: la punta de junio
        serie[t0 + timedelta(minutes=15 * k)] = 5000.0
    serie[datetime(2026, 7, 1, 1, 0)] = 300.0
    fecha, kw, sostenida = mayor_sostenida(serie, '2026-07')
    assert sostenida and fecha.month == 7 and fecha > datetime(2026, 7, 1, 0, 0)
    assert kw < 5000.0
    assert mayor_sostenida(serie, '2026-06')[1] == 5000.0

def test_072_rf40_una_hoja_vacia_se_recorre_sin_filas_y_sin_panico(tmp_path):
    """072:RF-40 — recorrer fila a fila una hoja vacía da cero filas. El 06-12 el «Con proyecto» de Nasca cayó con
    «PanicException: called Option::unwrap() on a None value» (calamine, sheet.rs): 424 hojas vacías de los libros de la
    distribuidora (la «|PRIVATE|RawData» de la medición, hojas de clientes sin datos) tumbaban el recorrido."""
    import openpyxl
    from convertersmartgrid.aplicacion.demanda_medida import abrir_libro, iterar_filas_de_hoja
    libro = openpyxl.Workbook()
    libro.active.title = 'Datos'
    libro.active.append(['cliente', 'kW'])
    libro.active.append(['A', 1.5])
    libro.create_sheet('Vacia')
    ruta = tmp_path / 'con_hoja_vacia.xlsx'
    libro.save(ruta)
    leido = abrir_libro(ruta)
    assert list(iterar_filas_de_hoja(leido, 'Vacia')) == []
    assert [list(f) for f in iterar_filas_de_hoja(leido, 'Datos')] == [['cliente', 'kW'], ['A', 1.5]]

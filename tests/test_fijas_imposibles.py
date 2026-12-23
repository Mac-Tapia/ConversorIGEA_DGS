"""MEJ27-FIJAS (orden del usuario del 21-11): una fija imposible se diagnostica, se corrige o se libera; nunca para.

Datos sintéticos: códigos y curvas inventados. El caso que lo motivó (un cliente con su FM ×3,33 en el libro de un mes
sin cambio en su cabecera, y su alimentador parado antes del primer flujo) está fuera del repositorio.
"""
from __future__ import annotations

import math
import threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.aplicacion import demanda_medida as dm
from convertersmartgrid.dominio import ajuste_cabecera as ac


def _funcion(modulo, nombre):
    """La función, o una aserción que dice que falta (rojo por aserción sobre el árbol de antes)."""
    f = getattr(modulo, nombre, None)
    assert f is not None, f'falta {modulo.__name__}.{nombre}'
    return f


def _curva(dias, kw, desde=datetime(2026, 10, 1), q=0.25):
    """Una curva de 15 minutos de ``dias`` días; ``kw(i)`` da el kW del registro i."""
    return [(desde + timedelta(minutes=15 * i), kw(i), kw(i) * q) for i in range(96 * dias)]


def _diaria(i, base, amplitud):
    """Un ciclo diario suave, sin atípicos."""
    return base + amplitud * math.sin(2 * math.pi * (i % 96) / 96.0)


def _cambio_fm(factor=0.3, salto=1 / 0.3):
    return {'codigo': '900001', 'aviso': 'FM_CAMBIADO', 'fm_anterior': 30.0, 'fm_actual': 100.0,
            'medidor_anterior': 'MX-1', 'medidor_actual': 'MX-2', 'razon_fm': 1 / factor, 'salto_energia': salto,
            'dia_anterior': '2026-09-30', 'kwh_anterior': 2400.0, 'dia': '2026-10-01', 'kwh': 8000.0,
            'factor_propuesto': factor, 'mes': '2026-10'}


# =========================================================================== (a) factor del medidor
def test_039_rf24_a_fm_cambiado_con_cabecera_estable_se_corrige_solo():
    """039:RF-24 (a) — el cliente mide más que su cabecera porque su FM pasó de 30 a 100 sin cambio en la cabecera: el
    diagnóstico deduce el factor (0,3) y lo da por corrección automática, con la cabecera de los dos días."""
    diag = _funcion(ac, 'diagnostico_fija_imposible')
    estable = _funcion(ac, 'cabecera_estable')
    desde = datetime(2026, 9, 30)
    cabecera = _curva(2, lambda i: _diaria(i, 400.0, 30.0), desde=desde)
    cliente = _curva(2, lambda i: (200.0 if i < 96 else 200.0 / 0.3) + _diaria(i, 0.0, 10.0), desde=desde)
    e = estable(cabecera, _cambio_fm())
    assert e['estable'] is True and e['razon'] == pytest.approx(1.0)
    r = diag('900001', cliente, cabecera, cambio_fm=_cambio_fm())
    assert r['causa'] == 'FM_CAMBIADO' and r['accion'] == 'corregir_factor' and r['factor'] == pytest.approx(0.3), r
    assert r['registros'] > 0 and r['exceso_max_kw'] > 0
    assert 'corrección automática' in r['texto'] and '30' in r['texto'] and '100' in r['texto']
    # Sin el cambio de FM, el mismo cliente no se corrige: la hipótesis lo dice con su factor.
    sin = diag('900001', cliente, cabecera)
    assert sin['accion'] == 'liberar_fija' and sin['factor_que_cabria'] < 1.0 and 'hipótesis' in sin['texto']


def test_039_rf24_a_si_la_cabecera_salta_con_el_fm_no_es_el_medidor():
    """039:RF-24 (a) — si la cabecera salta en los mismos días como el cliente, el cambio es de carga y no se corrige."""
    diag = _funcion(ac, 'diagnostico_fija_imposible')
    desde = datetime(2026, 9, 30)
    cabecera = _curva(2, lambda i: (300.0 if i < 96 else 1000.0) + _diaria(i, 0.0, 10.0), desde=desde)
    cliente = _curva(2, lambda i: (100.0 if i < 96 else 1010.0), desde=desde)
    assert _funcion(ac, 'cabecera_estable')(cabecera, _cambio_fm())['estable'] is False
    r = diag('900001', cliente, cabecera, cambio_fm=_cambio_fm())
    assert r is not None and r['accion'] != 'corregir_factor', r


def test_039_rf24_a_fm_cambiado_se_detecta_con_el_registro_del_dia_siguiente(tmp_path):
    """039:RF-24 (a), 004:RF-111 — el libro de un mes trae el registro de las 00:00 del día siguiente: el salto se mide
    entre días completos de cada mes. Antes el «último día» del mes anterior era ese registro suelto y el aviso no
    salía (en un caso real, ×297 en vez de ×3,82)."""
    from test_demanda_medida import _libro

    def libro(path, mes, dias, fm, ea, siguiente):
        filas = [['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'POT']]
        for d in dias:
            for k in range(24):
                filas.append(['900001', f'{d:02d}/{mes:02d}/2026', f'{k:02d}:00', ea, ea / 4, ea * 4])
        filas.append(['900001', siguiente, '00:00', ea, ea / 4, ea * 4])
        return _libro(path, {'Resumen': [['SUMINISTRO', 'EA_TOTAL', 'ERI_TOTAL', 'POT_MAX'],
                                         ['900001', ea * 24 * len(dias), ea * 6 * len(dias), ea * 4]],
                             'maestro_lib': [['numero_suministro', 'nombre_hoja_exportacion', 'fm',
                                              'numero_identificador'], ['900001', 'c900001', fm, 'MX']],
                             'c900001': filas})

    sep = libro(tmp_path / 'sep.xlsx', 9, (29, 30), 30.0, 10.0, '01/10/2026')
    octu = libro(tmp_path / 'oct.xlsx', 10, (1, 2), 100.0, 10.0 * 100 / 30, '03/10/2026')
    avisos = dm.fm_cambiados(octu, sep, '2026-10', '2026-09')
    assert len(avisos) == 1, 'el registro suelto del día siguiente tapa el salto del FM'
    (aviso,) = avisos
    assert (aviso['dia_anterior'], aviso['dia']) == ('2026-09-30', '2026-10-01'), aviso
    assert aviso['salto_energia'] == pytest.approx(100 / 30)


# =========================================================================== (b) registros aislados
def test_039_rf24_b_un_pico_aislado_se_excluye_como_dato_malo():
    """039:RF-24 (b) — un solo registro del cliente, atípico por Hampel, pasa de su cabecera: se excluye y se dice la
    mediana local que lo reemplaza; los que pasan muchos registros no son datos malos."""
    diag = _funcion(ac, 'diagnostico_fija_imposible')
    atipicos = _funcion(ac, 'registros_atipicos')
    cabecera = _curva(3, lambda i: _diaria(i, 500.0, 50.0))
    cliente = _curva(3, lambda i: 2000.0 if i == 130 else _diaria(i, 200.0, 20.0))
    raros = atipicos(cliente)
    assert list(raros) == [cliente[130][0]] and raros[cliente[130][0]] == pytest.approx(cliente[129][1], rel=0.05)
    r = diag('900001', cliente, cabecera)
    assert r['causa'] == 'REGISTROS_AISLADOS' and r['accion'] == 'excluir_registros', r
    (x,) = r['excluidos']
    assert x['de'] == 'cliente' and x['kw'] == 2000.0 and x['reemplazo_kw'] < 500.0
    assert 'Hampel' in r['texto']
    # Una curva plana no da atípicos por decimales.
    assert atipicos(_curva(1, lambda i: 100.0 + (i % 2) * 0.01)) == {}


def test_039_rf24_b_una_caida_aislada_de_la_cabecera_tambien_es_dato_malo():
    """039:RF-24 (b) — la cabecera cae a 5 kW en un registro (corte de su medidor): el cliente pasa ahí y se excluye."""
    cabecera = _curva(2, lambda i: 5.0 if i == 60 else _diaria(i, 500.0, 50.0))
    cliente = _curva(2, lambda i: _diaria(i, 200.0, 20.0))
    r = _funcion(ac, 'diagnostico_fija_imposible')('900001', cliente, cabecera)
    assert r['accion'] == 'excluir_registros' and r['excluidos'][0]['de'] == 'cabecera', r


# =========================================================================== (c) otro alimentador
def test_039_rf24_c_cabe_en_la_cabecera_de_otro_alimentador_se_propone():
    """039:RF-24 (c) — el cliente pasa siempre de su cabecera y cabe siempre en la del otro alimentador de la misma SET:
    se propone la reasignación con el margen mínimo, sin aplicarla."""
    diag = _funcion(ac, 'diagnostico_fija_imposible')
    cabecera = _curva(2, lambda i: _diaria(i, 150.0, 10.0))
    otra = _curva(2, lambda i: _diaria(i, 900.0, 50.0))
    cliente = _curva(2, lambda i: _diaria(i, 300.0, 30.0))
    # 039:RF-36: solo con una fuente que lo ponga en A2 (el radial del libro comercial).
    r = diag('900001', cliente, cabecera, vecinas={'A2': otra, 'A3': cabecera}, candidatos=['A2'])
    assert r['causa'] == 'OTRO_ALIMENTADOR' and r['alimentador'] == 'A2', r
    assert r['margen_min_kw'] > 0 and 'reasignarlo a A2' in r['texto']


# =========================================================================== (d) hipótesis con números
def test_039_rf24_d_sin_causa_cierta_dice_la_hipotesis_con_numeros():
    """039:RF-24 (d) — nada lo explica: la hipótesis más probable con el factor con que cabría y la fracción de la
    energía de la cabecera; nunca «no puede cuadrar» a secas."""
    cabecera = _curva(2, lambda i: _diaria(i, 300.0, 10.0))
    cliente = _curva(2, lambda i: _diaria(i, 330.0, 10.0))
    r = _funcion(ac, 'diagnostico_fija_imposible')('900001', cliente, cabecera)
    assert r['causa'] == 'HIPOTESIS' and r['accion'] == 'liberar_fija', r
    assert r['factor_que_cabria'] == pytest.approx(300.0 / 340.0, rel=0.05)
    assert r['fraccion_energia'] == pytest.approx(1.1, rel=0.02)
    assert 'hipótesis más probable' in r['texto'] and 'TC' in r['hipotesis'] and 'no puede cuadrar' not in r['texto']
    assert ac.diagnostico_fija_imposible('900001', _curva(1, lambda i: 10.0), cabecera) is None, 'si cabe, nada'


# =========================================================================== RF-25: liberar, no parar
def test_039_rf25_la_plausibilidad_libera_la_imposible_y_no_la_dudosa():
    """039:RF-25 — la fija que mide más que su cabecera se libera; la que solo deja casi nada a las escaladas, no."""
    objetivo = ac.Objetivo(2503.0, 800.0, 'M1', 'A1', '2026-10-15 15:15:00')
    f = ac.Fija('S1', 1806.5, 900.0, clientes=['900001'])
    evid = {'900001': {'supera_cabecera': {'registros': 5, 'exceso_max_kw': 162.0, 'fecha': '2026-10-21 13:15:00'},
                       'diagnostico': {'accion': 'liberar_fija', 'hipotesis': 'el FM no es el del libro'}}}
    r = ac.plausibilidad_fijas(objetivo, {'S1': f}, p_base_escaladas=6000.0, evidencia=evid)
    assert r.get('liberadas') == ['S1'] and r['fijas'][0]['liberar'], r
    assert 'el FM no es el del libro' in r['texto'] and 'calibra con el resto' in r['texto']
    assert r['fijas'][0]['motivos'][0]['diagnostico']['accion'] == 'liberar_fija'
    dudosa = ac.plausibilidad_fijas(objetivo, {'S1': f, 'S2': ac.Fija('S2', 518.0, 0.0, clientes=['900002'])},
                                    p_base_escaladas=6741.0 * 0.98)
    assert dudosa['estado'] == 'FIJA_A_REVISAR' and dudosa['liberadas'] == [], dudosa


# =========================================================================== la web: registrar y aplicar
def _ws(correcciones=None, curvas=None):
    return SimpleNamespace(lock=threading.RLock(), correcciones_medidor=list(correcciones or []),
                           curvas_cabecera={'J1': curvas or {}}, save=lambda: None)


def _parchear(monkeypatch, curva_cliente):
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, '_demanda_ruta', lambda *_a, **_k: Path('libro.xlsx'))
    monkeypatch.setattr(dm, 'curvas_de_clientes', lambda _libro, codigos, mes=None: ({'900001': curva_cliente}, []))
    return services


def _fila(**kw):
    fila = {'codigo': '900001', 'sed': 'S1', 'pot': 1000.0, 'ea': 600000.0, 'eri': 150000.0,
            'p_registro_kw': 1000.0 / 0.3 * 0.3, 'q_registro_kvar': 250.0, 'p_kw': 1000.0, 'q_kvar': 250.0,
            'fecha_registro': '01/10/2026 12:00', 'fm_cambiado': _cambio_fm(),
            'valores': {'coincidente': {'p_kw': 1000.0, 'q_kvar': 250.0}, 'maximo_mes': None}}
    fila.update(kw)
    return fila


def test_039_rf24_la_web_registra_la_correccion_automatica_con_su_evidencia(monkeypatch):
    """039:RF-24 (a), RF-23 — al preparar el plan, la corrección deducida se registra en el espacio con origen
    «automatico», su motivo y su evidencia, y la fila del cliente va por el factor; ya no queda evidencia de exceso."""
    cabecera = _curva(2, lambda i: _diaria(i, 500.0, 80.0))
    cliente = _curva(2, lambda i: 1000.0 + _diaria(i, 0.0, 20.0))
    services = _parchear(monkeypatch, cliente)
    ws = _ws(curvas={'M1': {'curva': cabecera, 'alimentador': 'A1'}})
    fila = _fila()
    ev = services._evidencia_fijas(ws, 'J1', '2026-10', [fila], 'M1')
    assert 'supera_cabecera' not in ev.get('900001', {}), ev
    assert len(ws.correcciones_medidor) == 1, 'la corrección deducida no se registra'
    (corr,) = ws.correcciones_medidor
    assert corr.get('origen') == 'automatico' and corr['factor'] == pytest.approx(0.3) and corr['desde'] == '2026-10'
    assert corr['evidencia']['fm_anterior'] == 30.0 and corr['evidencia']['fm_actual'] == 100.0
    assert corr['evidencia']['registros_sobre_la_cabecera'] > 0 and corr['motivo']
    assert fila['p_kw'] == pytest.approx(300.0) and fila['ea'] == pytest.approx(180000.0)
    assert fila['valores']['coincidente']['p_kw'] == pytest.approx(300.0)
    assert fila['correccion_medidor']['origen'] == 'automatico'
    # La del operador manda: con una (aquí la anulación con factor 1), no se deduce otra y queda el exceso.
    # 039:RF-39: la automática del primer espacio está en el registro común; la anulación del operador, registrada después.
    despues = (datetime.now() + timedelta(seconds=5)).isoformat(timespec='seconds')
    ws2 = _ws(correcciones=[{'codigo': '900001', 'factor': 1.0, 'desde': '2026-10', 'origen': 'operador',
                             'registrada': despues}],
              curvas={'M1': {'curva': cabecera, 'alimentador': 'A1'}})
    fila2 = _fila()
    ev2 = services._evidencia_fijas(ws2, 'J1', '2026-10', [fila2], 'M1')
    assert len(ws2.correcciones_medidor) == 1 and ev2['900001']['supera_cabecera']['registros'] > 0
    assert ev2['900001']['diagnostico']['accion'] == 'liberar_fija' and fila2['p_kw'] == 1000.0


def test_039_rf24_la_web_repara_el_registro_excluido_y_propone_la_reasignacion(monkeypatch):
    """039:RF-24 (b) y (c) — la fija que sale de un pico excluido va con la mediana local, dicho; la que cabe en otro
    alimentador del trabajo lleva la propuesta y su evidencia de exceso, para que el guion la libere."""
    cabecera = _curva(2, lambda i: _diaria(i, 500.0, 50.0))
    t_pico = datetime(2026, 10, 1, 12, 0)
    cliente = [(t, 2000.0 if t == t_pico else _diaria(i, 200.0, 20.0), 50.0) for i, (t, _k, _q)
               in enumerate(_curva(2, lambda i: 0.0))]
    services = _parchear(monkeypatch, cliente)
    ws = _ws(curvas={'M1': {'curva': cabecera, 'alimentador': 'A1'}})
    fila = _fila(fm_cambiado=None, p_registro_kw=2000.0, p_kw=2000.0)
    ev = services._evidencia_fijas(ws, 'J1', '2026-10', [fila], 'M1')
    assert (ev.get('900001') or {}).get('diagnostico', {}).get('accion') == 'excluir_registros', ev
    assert 'supera_cabecera' not in ev['900001']
    assert fila['registro_excluido']['kw'] == 2000.0 and fila['p_registro_kw'] < 500.0, fila
    assert not ws.correcciones_medidor

    cliente = _curva(2, lambda i: _diaria(i, 700.0, 30.0))
    services = _parchear(monkeypatch, cliente)
    ws = _ws(curvas={'M1': {'curva': cabecera, 'alimentador': 'A1'},
                     'M2': {'curva': _curva(2, lambda i: _diaria(i, 2000.0, 50.0)), 'alimentador': 'A2'}})
    fila = _fila(fm_cambiado=None, radial_libro='A2')                    # 039:RF-36: el libro lo pone en A2
    ev = services._evidencia_fijas(ws, 'J1', '2026-10', [fila], 'M1')
    assert ev['900001']['diagnostico']['accion'] == 'proponer_reasignacion'
    assert ev['900001']['supera_cabecera']['registros'] > 0 and fila['reasignacion_propuesta']['alimentador'] == 'A2'


def test_039_rf28_la_fija_que_hace_la_mayor_parte_no_se_libera_por_pocos_registros():
    """039:RF-28 — LL203 (27-11): SE80083 pasaba su cabecera en 15 registros de 2 976 y era el 68 % de su energía; no se
    libera, queda fija y se dice. Con poca energía, o pasándola en muchos registros, se libera como antes (RF-25)."""
    assert hasattr(ac, 'se_queda_fija'), 'falta 039:RF-28'
    objetivo = ac.Objetivo(3255.5, 1448.8, 'L-LL123', 'LL203', '2026-01-26 15:30:00')
    f = ac.Fija('SE80083', 2180.3, 400.0, clientes=['481000151'])

    def evid(fraccion, pocos):
        return {'481000151': {'supera_cabecera': {'registros': 15, 'exceso_max_kw': 1584.2, 'fecha': '2026-01-15 17:00'},
                              'diagnostico': {'causa': ac.CAUSA_HIPOTESIS, 'accion': 'liberar_fija',
                                              'fraccion_energia': fraccion, 'pocos_registros': pocos,
                                              'hipotesis': 'la cabecera no midió toda la carga'}}}

    queda = ac.plausibilidad_fijas(objetivo, {'SE80083': f}, p_base_escaladas=5000.0, evidencia=evid(0.676, True))
    assert queda['liberadas'] == [] and queda['fijas'][0].get('queda_fija'), queda
    assert 'Queda con su medida: pasa su cabecera solo en pocos registros' in queda['texto']
    assert ac.plausibilidad_fijas(objetivo, {'SE80083': f}, p_base_escaladas=5000.0,
                                  evidencia=evid(0.2, True))['liberadas'] == [], 'con pocos registros, cualquier energía'
    assert ac.plausibilidad_fijas(objetivo, {'SE80083': f}, p_base_escaladas=5000.0,
                                  evidencia=evid(0.676, False))['liberadas'] == ['SE80083']
    cabecera = _curva(31, lambda i: 3000.0)
    cliente = [(t, (3500.0 if i < 5 else 1500.0), q) for i, (t, _kw, q) in enumerate(cabecera)]
    d = ac.diagnostico_fija_imposible('481000151', cliente, cabecera)
    assert d['pocos_registros'] is True, d
    assert 'se queda fija' in d['texto'] and 'se reparte' not in d['texto'], 'el aviso dice lo que se hace'


def test_039_rf29_el_cliente_marcado_a_su_maxima_no_se_libera():
    """039:RF-29 — PA217 (27-11): el cliente que el operador marcó «a su máxima» no se libera aunque pase su cabecera en
    muchos registros: es su decisión, y se dice."""
    objetivo = ac.Objetivo(9447.0, 2668.0, 'L-PA235', 'PA217', '2026-01-15 20:00:00')
    f = ac.Fija('SE30940', 3309.7, 360.0, clientes=['700064806'])
    evid = {'700064806': {'supera_cabecera': {'registros': 400, 'exceso_max_kw': 900.0, 'fecha': '2026-03-27 03:15'},
                          'diagnostico': {'causa': ac.CAUSA_HIPOTESIS, 'accion': 'liberar_fija', 'pocos_registros': False,
                                          'fraccion_energia': 0.38, 'hipotesis': 'el FM no es el del libro'}}}
    libre = ac.plausibilidad_fijas(objetivo, {'SE30940': f}, p_base_escaladas=9000.0, evidencia=evid)
    assert libre['liberadas'] == ['SE30940']
    marcada = ac.plausibilidad_fijas(objetivo, {'SE30940': f}, p_base_escaladas=9000.0, evidencia=evid,
                                     del_operador=['700064806'])
    assert marcada['liberadas'] == [] and marcada['fijas'][0]['marcada_por_el_operador'], marcada
    assert 'el operador la marcó a su máxima' in marcada['texto']


# =========================================================================== RF-33 a RF-36 (2026-12-01, sistema Ica)
def test_039_rf33_dentro_de_la_tolerancia_de_medida_no_supera():
    """039:RF-33 — en Ica (julio de 2026) un alimentador dedicado salía con «1 507 registros, hasta 0 kW» y otro con 2
    registros de 1,9 kW (razón 1,014): es la misma medida con dos medidores. Hasta el 2 % no supera; por encima, sí."""
    supera = _funcion(ac, 'cliente_supera_cabecera')
    cabecera = _curva(2, lambda i: _diaria(i, 400.0, 40.0))
    igual = [(t, kw * 1.000001, q) for t, kw, q in cabecera]
    casi = [(t, kw * 1.015, q) for t, kw, q in cabecera]
    assert supera(igual, cabecera) is None and supera(casi, cabecera) is None
    fuera = supera([(t, kw * 1.05, q) for t, kw, q in cabecera], cabecera)
    assert fuera is not None and fuera['registros'] == len(cabecera), fuera


def test_039_rf34_la_cabecera_en_maniobra_no_cuenta():
    """039:RF-34 — en Ica la cabecera de un alimentador cayó de 1 500 a 1 kW durante horas mientras su cliente seguía en
    86 kW: la carga la llevaba otro alimentador. Los registros de maniobra (bajo la mitad de su mediana de ±12 h, al menos
    dos seguidos) no cuentan; una caída de un solo registro sigue siendo el dato malo de RF-24 (b)."""
    supera = _funcion(ac, 'cliente_supera_cabecera')
    caida = range(130, 142)                                           # tres horas del segundo día
    cabecera = _curva(3, lambda i: 1.0 if i in caida else _diaria(i, 1500.0, 100.0))
    cliente = _curva(3, lambda i: 86.0)
    assert supera(cliente, cabecera) is None
    assert _funcion(ac, 'registros_de_maniobra')(cabecera, [t for t, _k, _q in cabecera[130:142]])
    sola = _curva(3, lambda i: 1.0 if i == 130 else _diaria(i, 1500.0, 100.0))
    assert supera(cliente, sola)['registros'] == 1
    r = ac.diagnostico_fija_imposible('900001', cliente, sola)
    assert r['accion'] == 'excluir_registros', r


def test_039_rf66_una_transferencia_de_varios_dias_no_libera_las_fijas():
    """039:RF-66 — en Ica (febrero de 2026) un alimentador pasó su carga ocho días a otros tres: de 1 700 a 160 kW. La
    mediana de ±12 h bajó con la transferencia, sus cuatro clientes «superaban» la cabecera y se repartían con las
    escaladas. Se compara con la misma hora de los días vecinos; el factor malo de un cliente se sigue viendo."""
    supera = _funcion(ac, 'cliente_supera_cabecera')
    transferidos = range(96 * 20 + 58, 96 * 27 + 65)
    cabecera = _curva(60, lambda i: _diaria(i, 1500.0, 700.0) * (0.1 if i in transferidos else 1.0))
    cliente = _curva(60, lambda i: _diaria(i, 260.0, 60.0))
    assert supera(cliente, cabecera) is None
    assert ac.diagnostico_fija_imposible('900001', cliente, cabecera) is None
    # El valle de la noche, por debajo de la mitad de la mediana, no es una maniobra.
    de_noche = _curva(60, lambda i: 900.0 if 60 <= i % 96 < 84 else 100.0)
    malo = supera(de_noche, _curva(60, lambda i: _diaria(i, 1500.0, 700.0)))
    assert malo is not None and malo['registros'] > 60 * 5, malo
    assert ac.diagnostico_fija_imposible('900001', _curva(60, lambda i: 2600.0), cabecera)['accion'] == 'liberar_fija'


def test_039_rf35_el_alimentador_dedicado_mantiene_su_fija():
    """039:RF-35 — en Ica tres clientes eran todo su alimentador (energía del 100 al 101 % de su cabecera) y sus fijas
    se liberaban a las escaladas. El cliente que es su alimentador se queda con su medida, a escala 1, y se dice."""
    cabecera = _curva(2, lambda i: _diaria(i, 370.0, 30.0))
    # El medidor del cliente lee un 1 % más y en los arranques va un registro por delante: excesos de más del 2 %.
    cliente = [(t, kw * 1.01 * (1.06 if i % 96 in (4, 5) else 1.0), q) for i, (t, kw, q) in enumerate(cabecera)]
    assert ac.cliente_supera_cabecera(cliente, cabecera) is not None
    r = _funcion(ac, 'diagnostico_fija_imposible')('900001', cliente, cabecera, vecinas={
        'A9': _curva(2, lambda i: _diaria(i, 5000.0, 100.0))}, candidatos=[])
    assert r['causa'] == 'ALIMENTADOR_DEDICADO' and r['accion'] == 'mantener_fija', r
    assert 0.9 <= r['fraccion_energia'] <= 1.05 and 'escala 1' in r['texto']


def test_039_rf35_la_web_no_libera_la_fija_del_alimentador_dedicado(monkeypatch):
    """039:RF-35 — en el plan, la fija del alimentador dedicado no lleva evidencia de exceso (no se libera) y su
    diagnóstico se dice."""
    cabecera = _curva(2, lambda i: _diaria(i, 370.0, 30.0))
    cliente = [(t, kw * 1.01 * (1.06 if i % 96 in (4, 5) else 1.0), q) for i, (t, kw, q) in enumerate(cabecera)]
    services = _parchear(monkeypatch, cliente)
    ws = _ws(curvas={'M1': {'curva': cabecera, 'alimentador': 'A1'},
                     'M2': {'curva': _curva(2, lambda i: _diaria(i, 5000.0, 100.0)), 'alimentador': 'A2'}})
    fila = _fila(fm_cambiado=None)
    ev = services._evidencia_fijas(ws, 'J1', '2026-10', [fila], 'M1')
    assert ev['900001']['diagnostico']['accion'] == 'mantener_fija', ev
    assert 'supera_cabecera' not in ev['900001'] and 'reasignacion_propuesta' not in fila


def test_039_rf36_sin_una_fuente_que_lo_ponga_alli_no_se_propone_reasignar():
    """039:RF-36 — en Ica seis clientes de cuatro SET se «proponían» al mismo alimentador, el de más margen del sistema,
    sin que ninguna fuente los pusiera en él. Sin fuente, no hay propuesta: queda la hipótesis con sus números."""
    diag = _funcion(ac, 'diagnostico_fija_imposible')
    cabecera = _curva(2, lambda i: _diaria(i, 150.0, 10.0))
    otra = _curva(2, lambda i: _diaria(i, 900.0, 50.0))
    cliente = _curva(2, lambda i: _diaria(i, 300.0, 30.0))
    r = diag('900001', cliente, cabecera, vecinas={'A2': otra})
    assert r['causa'] == 'HIPOTESIS' and 'reasignarlo' not in r['texto'], r
    r = diag('900001', cliente, cabecera, vecinas={'A2': otra}, candidatos=['A7'])
    assert r['causa'] == 'HIPOTESIS', 'una fuente que dice otro alimentador, en el que no cabe: tampoco'


def test_039_rf37_la_fija_coincidente_es_la_media_de_la_misma_hora(tmp_path):
    """039:RF-37 — en Ica (julio de 2026) la cabecera de un alimentador dedicado daba 3 295 kW (la media de la hora que
    termina en el instante, 004:RF-112) y su fija 3 019 kW, el registro de 15 minutos de ese instante, cuando la media del
    cliente en esa hora era 3 389 kW. La fija coincidente es la media de la misma ventana; sin la hora completa, el
    registro del instante."""
    from openpyxl import Workbook

    ea = [905.0, 880.0, 846.75, 754.8, 864.0, 832.5]                 # kWh de 15 min: 4 × EA = kW
    eri = [100.0, 120.0, 80.0, 60.0, 90.0, 70.0]
    hoja = [['CLIENTE / GRUPO', '700'], [], ['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'POT']]
    for k, (e, r) in enumerate(zip(ea, eri)):
        hoja.append(['700', '22/07/2026', f'{11 + (k + 1) // 4:02d}:{15 * ((k + 1) % 4):02d}', e, r, e * 4])
    wb = Workbook()
    wb.remove(wb.active)
    for nombre, filas in {'Resumen': [['SUMINISTRO', 'EA_TOTAL', 'ERI_TOTAL', 'POT_MAX'], ['700', 9000.0, 900.0, 3620.0]],
                          'maestro_lib': [['numero_suministro', 'nombre_hoja_exportacion'], ['700', 'cli700']],
                          'cli700': hoja}.items():
        ws = wb.create_sheet(nombre)
        for fila in filas:
            ws.append(fila)
    wb.save(tmp_path / 'c.xlsx')
    instante = datetime(2026, 7, 22, 12, 0)                          # 11:15, 11:30, 11:45 y 12:00
    reg, _ = dm.registros_de_maxima(tmp_path / 'c.xlsx', {'700': 3620.0}, instante=instante, solo_instante=True)
    assert reg['700'][2] == pytest.approx(4 * sum(ea[:4]) / 4), reg
    assert reg['700'][1] == pytest.approx(4 * sum(eri[:4]) / 4)
    reg, _ = dm.registros_de_maxima(tmp_path / 'c.xlsx', {'700': 3620.0}, instante=datetime(2026, 7, 22, 11, 30),
                                    solo_instante=True)
    assert reg['700'][2] == pytest.approx(4 * ea[1]), 'sin la hora completa, el registro del instante'


def test_039_rf38_el_alimentador_con_todas_sus_sed_fijas_se_valida_con_sus_perdidas():
    """039:RF-38 — en Ica un alimentador con todas sus SED fijas daba «no se puede repartir» (600,5 kW de fijas frente a
    604,8 kW de cabecera) y otro «no puede cuadrar» (415,3 kW de fijas y 11,7 kW de pérdidas frente a 412,7 kW). Con las
    fijas a escala 1 y sin escaladas, vale si el flujo se aparta como mucho la tolerancia de medida más sus pérdidas."""
    valida = _funcion(ac, 'dedicado_valido')
    ok, texto = valida(medido_kw=412.7, flujo_kw=415.3 + 11.7, perdidas_kw=11.7)
    assert ok and 'escala 1' in texto and '412,7' in texto.replace('.', ','), texto
    ok, _ = valida(medido_kw=604.8, flujo_kw=600.5 + 4.0, perdidas_kw=4.0)
    assert ok
    ok, texto = valida(medido_kw=3295.0, flujo_kw=3900.0, perdidas_kw=110.0)
    assert not ok and 'medidores' in texto, texto


def test_039_rf38_en_el_cuadre_de_un_sistema_el_dedicado_vale_y_los_demas_cuadran():
    """039:RF-38 — la calibración de un sistema (cuadre conjunto, el de Ica) con un alimentador cuyas SED son todas de su
    cliente: vale con sus fijas a escala 1 dentro de la tolerancia de medida más sus pérdidas, los demás cuadran en los
    mismos flujos y el proyecto queda cuadrado."""
    from test_ajuste_cabecera import RedDeVariosAlimentadores, _maxima, _proyecto, _cliente

    repartos, objetivos = _proyecto(3, seed=3)
    o = ac.objetivo_de(_maxima(alimentador='D', medidor='MD', kw=412.7, kvar=80.0))
    fijas = ac.fijas_de([_cliente('9', 'D_S1', 415.3, ea=1.0, eri=0.2)], o)
    repartos['D'] = ac.reparto_inicial(o, fijas, {'D_S1': (1.0, 0.1)}, {})
    objetivos['D'] = o
    assert repartos['D'].causa['estado'] == 'SOLO_FIJAS'
    res = ac.cuadrar_conjunto(repartos, objetivos, RedDeVariosAlimentadores().medir, tolerancia=0.001)
    assert 'D' in res.dedicados and 'D' not in res.imposibles, (res.dedicados, res.imposibles)
    assert res.cuadrado and res.cumple('D'), res.motivo
    assert res.repartos['D'].fijas['D_S1'][0] == pytest.approx(415.3), 'la fija no cambia'


def test_039_rf39_las_correcciones_de_un_medidor_valen_en_cualquier_espacio(tmp_path, monkeypatch):
    """039:RF-39 — usuario, 2026-12-01: lo corregido en LL202 y LL203 uno a uno no se aplicaba al sistema, que corría en
    otro espacio (L-LL123 dio 30 474 kW en vez de 3 047 kW). Una corrección registrada en un espacio vale en cualquier
    otro; las que ya estaban en los espacios entran la primera vez, y con varias del mismo medidor manda la última."""
    import json

    from convertersmartgrid.presentacion.web import services

    vigentes = getattr(services, 'correcciones_vigentes', None)
    assert vigentes is not None, 'falta el registro común de la empresa (039:RF-39)'
    monkeypatch.setenv('CSG_EMPRESA_DATA', str(tmp_path / '_empresa'))
    previo = tmp_path / 'web' / 'w0' / 'workspace.json'
    previo.parent.mkdir(parents=True)
    previo.write_text(json.dumps({'correcciones_cabecera': [
        {'medidor': 'M-1', 'factor': 0.1, 'absoluto': True, 'desde': '2026-01', 'motivo': '',
         'registrada': '2026-11-26T15:09:51'}]}), encoding='utf-8')
    from convertersmartgrid.dominio import correcciones_empresa

    # 039:RF-56: el registro vive en el dominio, para que toda lectura de medidor lo aplique.
    monkeypatch.setattr(correcciones_empresa, 'espacios_para_el_registro', lambda: [previo])

    def espacio():
        return SimpleNamespace(lock=threading.RLock(), correcciones_cabecera=[], correcciones_medidor=[],
                               save=lambda: None)
    a, b = espacio(), espacio()
    assert [c['medidor'] for c in vigentes(b, 'correcciones_cabecera')] == ['M-1'], 'la ya registrada entra sola'
    services.registrar_correccion_cabecera(a, 'M-2', 0.5, False, '2026-02', 'otro medidor')
    vistas = vigentes(b, 'correcciones_cabecera')
    assert [c['medidor'] for c in vistas] == ['M-1', 'M-2'] and b.correcciones_cabecera == []
    services.registrar_correccion_cabecera(a, 'M-1', 1.0, False, '2026-01', 'anulada')
    ultima = [c for c in vigentes(b, 'correcciones_cabecera') if c['medidor'] == 'M-1'][-1]
    assert ultima['factor'] == 1.0 and not ultima['absoluto'], 'la última registrada manda'


def test_039_rf40_el_de_solo_fijas_vale_con_la_diferencia_de_medidores_dicha():
    """039:RF-40 — sistema Ica (2026-12-01): un alimentador de solo fijas daba +7,0 % (3 526,6 kW con 137,5 kW de
    pérdidas frente a 3 295,0 kW) y, inválido, dejó sin validar a los 30. Sin escaladas no hay nada que calibrar: vale
    con la diferencia dicha y sus fijas intactas; con escaladas y fuera de tolerancia, sigue sin valer."""
    from test_ajuste_cabecera import RedDeVariosAlimentadores, _maxima, _proyecto, _cliente

    repartos, objetivos = _proyecto(3, seed=3)
    o = ac.objetivo_de(_maxima(alimentador='D', medidor='MD', kw=3295.0, kvar=800.0))
    fijas = ac.fijas_de([_cliente('9', 'D_S1', 3389.1, ea=1.0, eri=0.2)], o)
    repartos['D'] = ac.reparto_inicial(o, fijas, {'D_S1': (1.0, 0.1)}, {})
    objetivos['D'] = o
    assert repartos['D'].causa['estado'] == 'SOLO_FIJAS'
    res = ac.cuadrar_conjunto(repartos, objetivos, RedDeVariosAlimentadores().medir, tolerancia=0.001)
    assert 'D' in res.dedicados and 'D' not in res.imposibles, (res.dedicados, res.imposibles)
    assert res.dedicados['D'].get('diferencia_medidores') and 'revise el medidor' in res.dedicados['D']['texto']
    assert res.cuadrado and res.cumple('D'), res.motivo
    assert res.repartos['D'].fijas['D_S1'][0] == pytest.approx(3389.1), 'la fija no cambia'
    assert ac.fijas_de_su_cabecera(3389.1, 3295.0) and not ac.fijas_de_su_cabecera(30.0, 300.0),         'con 30 kW de fijas frente a 300 kW falta carga: no es una diferencia de medidores'


def test_039_rf40_el_dedicado_con_escaladas_al_minimo_no_se_invalida_por_ellas():
    """039:RF-40 — sistema Ica (2026-12-01): las fijas llenaban la cabecera (412,7 de 412,7 kW) y el alimentador valía
    con sus pérdidas, pero sus 5 escaladas en cero (ESCALADAS_CASI_CERO) lo invalidaban. Dedicado, se avisa sin invalidar;
    sin ser dedicado, invalida como siempre (015:RF-71)."""
    from apoyo import cargar_herramienta
    import inspect

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf40', tools_en_path=True)
    firma = inspect.signature(guion.validar_cargas_nativas)
    assert 'dedicado' in firma.parameters, 'falta 039:RF-40: la validación no sabe que el alimentador es dedicado'
    fuente = inspect.getsource(guion)
    assert fuente.count('dedicado=bool(') == 2, 'las dos validaciones (un alimentador y el sistema) lo pasan'
    casi = ac.escaladas_casi_cero('TA', {f'S{i}': 0.0 for i in range(5)}, 0.02, 300.0, 412.7)
    assert casi['invalida'], 'sin ser dedicado (73 % de fijas), las escaladas en cero invalidan (015:RF-71)'


def test_039_rf41_desde_el_90_por_ciento_de_fijas_es_dedicado_y_vale():
    """039:RF-41 — usuario, 2026-12-01: con sus fijas en el 90 % o más de su cabecera, el alimentador es dedicado a sus
    clientes: sus escaladas al mínimo se avisan y la calibración vale. Chincha: 504,4 de 507,0 kW (99 %) y un factor de
    0,0026; por debajo de la banda (79 %), las escaladas casi en cero siguen sin valer."""
    escaladas = {'S1': 0.4, 'S2': 0.3, 'S3': 0.2, 'S4': 0.1}
    casi = ac.escaladas_casi_cero('PE', escaladas, 0.0026, 504.4, 507.0, fijas_coincidentes=True)
    assert casi and not casi['invalida'] and casi['dedicado'], casi
    assert 'dedicado a sus clientes' in casi['aviso']
    # Con las fijas del máximo de cada mes (AL209, 2026-11-06) el 99 % no dice que sea dedicado: sigue sin valer.
    casi = ac.escaladas_casi_cero('PE', escaladas, 0.0026, 504.4, 507.0)
    assert casi['invalida'] and not casi['dedicado'], casi
    casi = ac.escaladas_casi_cero('X', {'S1': 0.4, 'S2': 0.3}, 0.02, 400.0, 507.0, fijas_coincidentes=True)
    assert casi['invalida'] and not casi['dedicado'], casi


def test_una_sola_fija_a_su_maximo_del_mes_no_suma_dias_distintos():
    """095:RF-7 — PN105 de Chincha (2026-12-18): una fija en el 83 % de la cabecera y ninguna escalada bajo 1 kW. Con una
    escalada casi en cero, o con varias fijas de días distintos, sigue sin valer."""
    def invalida(escaladas, **k):
        return ac.escaladas_casi_cero('X', escaladas, 0.0458, 430.6, 519.0, **k)['invalida']

    assert not invalida({'S1': 26.9, 'S2': 56.1}, una_fija=True)
    assert invalida({'S1': 26.9, 'S2': 56.1}) and invalida({'S1': 0.4, 'S2': 82.6}, una_fija=True)


def test_039_rf41_el_fallo_del_reparto_no_invalida_a_los_demas():
    """039:RF-41 — en los sistemas del 2026-12-01, dos o tres alimentadores con las escaladas casi en cero dejaban sin
    validar a todos (015:RF-49). Ese fallo es del reparto de ese alimentador, no del flujo común. Desde 039:RF-47 ningún
    fallo invalida a los demás; esta clasificación solo nombra la causa en el aviso del que falla."""
    from apoyo import cargar_herramienta

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf41', tools_en_path=True)
    solo = getattr(guion, '_fallo_solo_de_su_reparto', None)
    assert solo is not None, 'falta 039:RF-41: el fallo de un alimentador siempre invalida el proyecto'

    def inf(*tipos):
        return {'validacion_posterior_nativa': {'status': 'REQUIERE_DISTRIBUCION',
                                                'fallos': [{'tipo': t} for t in tipos]}}
    assert solo(inf('ESCALADAS_CASI_CERO'))
    assert not solo(inf('ESCALADAS_CASI_CERO', 'CARGA_NO_CONSUME')), 'con un fallo de consumo, la causa es el consumo'
    assert not solo(inf()), 'sin fallos que lo expliquen, no se da por local'
    por_zonas = {'validacion_posterior_nativa': {'Z1': inf('ESCALADAS_CASI_CERO')['validacion_posterior_nativa']}}
    assert solo(por_zonas)


def test_039_rf42_el_cliente_que_pasa_su_cabecera_en_muchos_registros_se_calibra_como_dedicado():
    """039:RF-42 — usuario, 2026-12-04: «la calibración es su máxima de cada alimentador y, si existen sus medidores, no
    debería haber esa respuesta». Pisco: PA110 y PA218, con su medidor y todo 2026 medido, quedaban fuera de servicio
    porque su cliente medía el 99,6 % y el 100,2 % de su energía. Se calibran con su medida como dedicados (RF-35), con
    el aviso de revisar la tabla; con excesos sueltos (2 %), dedicado sin más."""
    diagnostico = _funcion(ac, 'diagnostico_fija_imposible')
    cabecera = _curva(2, lambda i: _diaria(i, 370.0, 30.0))
    cliente = [(t, kw * 1.03, q) for t, kw, q in cabecera]           # lo pasa en todos los registros
    r = diagnostico('900001', cliente, cabecera, vecinas={}, candidatos=[])
    assert r['causa'] == 'EQUIVALENCIA_DUDOSA' and r['accion'] == 'mantener_fija', r
    assert r['fraccion_registros'] >= 0.05 and 'equivalencias' in r['texto'] and 'se calibra' in r['texto'], r['texto']
    sueltos = [(t, kw * 1.01 * (1.06 if i % 96 in (4, 5) else 1.0), q) for i, (t, kw, q) in enumerate(cabecera)]
    assert diagnostico('900001', sueltos, cabecera, vecinas={}, candidatos=[])['causa'] == 'ALIMENTADOR_DEDICADO'


def test_039_rf42_la_equivalencia_dudosa_no_deja_fuera_de_servicio():
    """039:RF-42, 022:RF-112 — con su medidor no queda fuera de servicio ni con la demanda del archivo: el plan ya no
    aparta al alimentador por la equivalencia dudosa."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.ajuste_plan)
    assert 'no parece su cabecera' not in fuente and "== 'revisar_equivalencia'" not in fuente
    assert not hasattr(services, '_demanda_del_archivo'), 'la demanda del archivo ya no se escribe (022:RF-112)'


# =========================================================================== 039:RF-58 fija sin consumo
def test_039_rf58_la_fija_en_cero_se_queda_en_cero():
    """039:RF-58 — usuario (Nasca, 2026-12-12): una fija con 0 kW se queda en 0, como en la tabla cruzada (su cliente
    está cortado o dejó de operar); no se libera ni va con las escaladas."""
    objetivo = ac.Objetivo(976.0, 220.0, 'M2', 'A2', '2026-01-09 20:30:00')
    cero = ac.Fija('S0', 0.0, 0.0, clientes=['900010'], derivaciones=[{'ea': 0.0}])
    r = ac.plausibilidad_fijas(objetivo, {'S0': cero}, p_base_escaladas=4000.0, horas_mes=744.0)
    assert r['liberadas'] == [], r
    assert not r['fijas'][0]['motivos']


def test_039_rf59_la_fija_en_cero_se_valida_contra_otro_nis():
    """039:RF-59 — usuario (Nasca, 2026-12-12): «o puede que tenga otro NIS; debe validar los valores cero de las fijas, o
    cambio de alimentador o SED». La fija queda en 0 y se dice dónde consume su cliente, si consume."""
    from convertersmartgrid.aplicacion.demanda_medida import otro_nis_de_la_fija, texto_de_la_fija_en_cero
    cero = {'codigo': '700090487', 'nombre': 'Minera Ejemplo S.A.C.', 'sed': 'SE70086', 'p_registro_kw': 0.0}
    todos = [cero, {'codigo': '700099999', 'nombre': 'MINERA EJEMPLO SAC', 'sed': 'SE1', 'radial': 'X2', 'pot': 0},
             {'codigo': '700088888', 'nombre': 'minera ejemplo s.a.c.', 'sed': 'SE2', 'radial': 'X3', 'pot': 210.0,
              'ea': 90000.0},
             {'codigo': '700077777', 'nombre': 'Otro Cliente', 'sed': 'SE3', 'radial': 'X3', 'pot': 50.0}]
    otros = otro_nis_de_la_fija(cero, todos)
    assert [o['codigo'] for o in otros] == ['700088888']
    texto = texto_de_la_fija_en_cero(cero, otros)
    assert 'queda en 0' in texto and 'SE2' in texto and 'X3' in texto
    assert 'cortado o fuera de operación' in texto_de_la_fija_en_cero(cero, [])


def test_039_rf60_la_fija_en_cero_que_vuelve_a_consumir_va_con_su_maximo_siguiente():
    """039:RF-60 — usuario (Nasca, 2026-12-12): 0 en el instante y consumo en meses posteriores es un corte de ese
    momento: vale el máximo del primer mes en que vuelve a consumir; si no vuelve, ``None`` (queda en 0)."""
    from convertersmartgrid.aplicacion.demanda_medida import maximo_siguiente
    meses = [('2026-02', [{'codigo': '7001', 'pot': 0.0}]),
             ('2026-03', [{'codigo': '7001', 'pot': 180.0, 'fecha_registro': '12/03/2026 19:45'}]),
             ('2026-04', [{'codigo': '7001', 'pot': 250.0}])]
    sig = maximo_siguiente('7001', meses)
    assert sig['mes'] == '2026-03' and sig['pot'] == 180.0
    assert maximo_siguiente('7002', meses) is None
    assert maximo_siguiente('7001', [('2026-02', [{'codigo': '7001', 'pot': 0}])]) is None



def test_039_rf60_el_maximo_siguiente_sale_de_la_evolucion_de_los_fijos(monkeypatch):
    """039:RF-60 — el máximo siguiente se toma de la evolución de los clientes fijos (105), no releyendo los libros."""
    from convertersmartgrid.presentacion.web import services
    evol = {'clientes': [{'codigo': '7001', 'anteriores': [], 'meses': [
        {'mes': '2026-01', 'p_max': 0.0}, {'mes': '2026-02', 'p_max': 0.0},
        {'mes': '2026-04', 'p_max': 120.0, 'q_en_p_max': 30.0, 'fecha_p_max': '2026-04-02T19:00'},
        {'mes': '2026-05', 'p_max': 300.0}]},
        {'codigo': '7009', 'anteriores': [], 'meses': [{'mes': m, 'p_max': 0.0} for m in ('2026-01', '2026-02')]}]}
    monkeypatch.setattr(services, '_evolucion_del_anio', lambda ws, alim, anio: evol)
    sig = services.maximo_siguiente_del_anio(None, '7001', 'X1', '2026-01')
    assert (sig['mes'], sig['pot'], sig['q_registro_kvar']) == ('2026-04', 120.0, 30.0)
    assert services.maximo_siguiente_del_anio(None, '7009', 'X1', '2026-01') is None

def test_la_fija_sin_consumo_y_sin_registro_se_reconoce_y_la_cortada_queda_en_cero():
    """039:RF-61, 039:RF-62 — LL202 (2026-12-14): 700090487 sin registro y con 0 kW del mes es fija en 0; como el libro
    la da «Cortado, según Facturación», queda en 0. Sin esa nota, su SED iría al reparto por kVA."""
    from convertersmartgrid.presentacion.web.services import _fija_cortada, _kw_o_cero

    assert _kw_o_cero(None) == 0.0 and _kw_o_cero('') == 0.0 and _kw_o_cero('x') == 0.0 and _kw_o_cero(12.5) == 12.5
    assert _fija_cortada({'motivo': '<=== Cortado, según Facturación'})
    assert _fija_cortada({'nota': 'Suministro dado de baja'}) and _fija_cortada({'motivo': 'RETIRADO'})
    assert not _fija_cortada({'motivo': 'sin EA o ERI'}) and not _fija_cortada({})
    assert _fija_cortada({'nota_asignacion': '<=== Cortado, según Facturación'})
    assert not _fija_cortada({'nombre': 'Corte y Confección SAC'})

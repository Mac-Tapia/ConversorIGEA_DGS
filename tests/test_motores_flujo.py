"""Spec 083: los motores de flujo del oráculo dan lo mismo en la misma red.

Spec 115, RF-7: el motor calcula como el TechRef de PowerFactory 2024; cada prueba compara con la ecuación del TechRef
calculada aquí mismo, no con el propio motor.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from convertersmartgrid.adaptadores.digital_twin import flujo as fl
from convertersmartgrid.adaptadores.digital_twin import motores_flujo as mf
from convertersmartgrid.adaptadores.digital_twin.flujo import SistemaMallado

S_BASE = 10.0      # MVA, la del oráculo

EXTERNOS = ('newton', 'pgm', 'dss')


def _red(n=40, z=complex(0.004, 0.003), lazo=True):
    """Una línea de ``n`` barras con un lazo, fuente en la 0 y carga en cada barra."""
    pares = [(i, i + 1) for i in range(n - 1)] + ([(5, 15)] if lazo else [])
    a = np.array([p for par in pares for p in par], dtype=np.int64)
    b = np.array([q for p, q in pares for q in (q, p)], dtype=np.int64)
    aristas = np.vstack([a, b])
    zs = np.full(len(a), z, dtype=complex)
    fuente = np.zeros(n, dtype=bool)
    fuente[0] = True
    consigna = np.ones(n)
    return SistemaMallado(aristas, zs, fuente, consigna, np.ones(n, dtype=bool)), np.full(n, 0.002 + 0.0005j)


def _disponible(motor):
    sis, s = _red(6, lazo=False)
    try:
        mf.MOTORES[motor](sis, s)
    except mf.MotorNoDisponible as exc:
        pytest.skip(str(exc))


@pytest.mark.parametrize('motor', ('anderson', *EXTERNOS))
def test_todos_dan_las_mismas_tensiones(motor):
    """083:RF-16, 083:RF-19 — la misma red, la misma respuesta que el Z-bus."""
    _disponible(motor)
    sis, s = _red()
    ref = sis.resolver(s)
    sol = mf.MOTORES[motor](sis, s)
    assert sol.convergio
    assert sol.v == pytest.approx(ref.v, abs=1e-3)
    assert sol.perdidas_pu == pytest.approx(ref.perdidas_pu, rel=0.05)


def test_auto_usa_newton_si_el_zbus_se_rinde(monkeypatch):
    """083:RF-17 — dice cuál decidió."""
    sis, s = _red()
    assert mf.resolver_con(sis, s)[1] == 'zbus'
    monkeypatch.setitem(mf.MOTORES, 'zbus', lambda si, ca: mf._sin_converger(si, ca))
    _disponible('newton')
    sol, nombre = mf.resolver_con(sis, s)
    assert nombre == 'newton' and sol.convergio


def test_la_variable_elige_el_motor_y_uno_desconocido_se_dice(monkeypatch):
    """083:RF-17."""
    sis, s = _red()
    monkeypatch.setenv(mf.VARIABLE_MOTOR, 'anderson')
    assert mf.resolver_con(sis, s)[1] == 'anderson'
    with pytest.raises(ValueError, match='desconocido'):
        mf.resolver_con(sis, s, 'otro')


def test_sin_el_motor_no_se_bloquea(monkeypatch):
    """083:RF-18 — cede a otro."""
    def no_esta(_si, _ca):
        raise mf.MotorNoDisponible('no está')

    monkeypatch.setitem(mf.MOTORES, 'newton', no_esta)
    monkeypatch.setitem(mf.MOTORES, 'zbus', no_esta)
    sis, s = _red()
    sol, nombre = mf.resolver_con(sis, s)
    assert sol.convergio and nombre == 'zbus'


# ------------------------------------------------------------------ 115:RF-7, el motor como el TechRef
def _dos_barras(z: complex, *, y_extremo=None, s_shunt=None, ru=None, rw=None) -> SistemaMallado:
    """Fuente a 1 p.u. en la barra 0 y una rama ``z`` (p.u.) hasta la barra 1."""
    return SistemaMallado(np.array([[0, 1], [1, 0]]), np.array([z, z]), np.array([True, False]), np.array([1.0, 0.0]),
                          np.ones(2, dtype=bool), ru, rw, s_shunt, y_extremo)


def _recibe(sol, z: complex) -> complex:
    """Lo que llega por la rama serie a la barra 1: V2·conj((V1 − V2)/z), con V1 = 1."""
    v2 = sol.v[1] * np.exp(1j * sol.theta[1])
    return complex(v2 * np.conj((1.0 - v2) / z))


def test_115_rf7_a_linea_con_media_susceptancia_en_cada_extremo():
    """115:RF-7 (a) — Y = (G'1 + jB'1)·l con G'1 = B'1·tgδ1 y la mitad en cada extremo (OverheadLineModels ec. 6, 7 y 9).

    Un cable de 10 kV de 8 km en vacío: sin su capacidad la tensión del extremo era 1 p.u. y la cabecera no daba Q.
    """
    b1 = 2 * math.pi * 50 * 0.35                              # µS/km desde cline (µF/km): ω·C'1
    z, y = fl.linea_pi(0.125, 0.11, 8.0, cline=0.35, tline=4e-4)
    assert z == pytest.approx(complex(0.125, 0.11) * 8.0)
    assert y == pytest.approx(complex(b1 * 4e-4, b1) * 1e-6 * 8.0)
    z2, y2 = fl.linea_pi(0.125, 0.11, 8.0, bline=b1, gline=0.0, nlnum=2)
    assert z2 == pytest.approx(z / 2) and y2 == pytest.approx(complex(0.0, b1) * 1e-6 * 16.0)

    zb = 10.0 ** 2 / S_BASE
    zp, yp = z / zb, y * zb
    sol = _dos_barras(zp, y_extremo=np.array([yp / 2, yp / 2])).resolver(np.zeros(2))
    v2 = 1.0 / (1.0 + zp * yp / 2)                           # π en vacío: divisor entre z e Y/2
    assert sol.convergio and sol.v[1] == pytest.approx(abs(v2), abs=1e-10)
    assert sol.v[1] > 1.0                                    # el efecto Ferranti del cable
    assert sol.s_fuentes[0] == pytest.approx(np.conj(yp / 2 + (1.0 - v2) / zp), abs=1e-10)
    assert sol.s_fuentes[0].imag < 0                         # la cabecera recibe Q capacitiva


def test_115_rf7_b_transformador_con_xsc_y_rama_magnetizante():
    """115:RF-7 (b) — xsc = √(zsc² − rsc²) (2-W-Transformer_3Phase ec. 4 a 6) y la rama magnetizante (ec. 13 a 15).

    Se resuelve la T del TechRef por nodos, con su nodo del medio, y se compara con el motor, que la lleva en π.
    """
    strn, uk, pcu, i0, pfe = 0.5, 4.0, 6.54, 1.5, 1.1
    zsc, rsc = uk / 100, pcu / 1000 / strn
    xsc = math.sqrt(zsc ** 2 - rsc ** 2)
    z0, ya0, yb0 = fl.transformador_pi(strn, uk, pcu)
    assert z0 == pytest.approx(complex(rsc, xsc)) and ya0 == 0 and yb0 == 0
    assert z0.imag < zsc                                     # antes x = uk: la resistencia contaba dos veces

    z_m = 1 / (i0 / 100)
    r_fe = strn / (pfe / 1000)
    x_m = 1 / math.sqrt(1 / z_m ** 2 - 1 / r_fe ** 2)
    y_m = 1 / r_fe + 1 / (1j * x_m)
    z1 = z2 = complex(rsc / 2, xsc / 2)
    s_lt = (0.4 + 0.15j) / S_BASE                            # carga de impedancia constante en baja, p.u. del sistema
    y_lt = np.conj(s_lt) * S_BASE / strn                     # su admitancia en p.u. del transformador
    a = np.array([[1 / z1 + y_m + 1 / z2, -1 / z2], [-1 / z2, 1 / z2 + y_lt]])
    vm, v2 = np.linalg.solve(a, np.array([1 / z1, 0.0]))
    s_fuente = np.conj((1 - vm) / z1) * strn / S_BASE

    z, ya, yb = fl.transformador_pi(strn, uk, pcu, curmg=i0, pfe=pfe)
    sis = _dos_barras(z * S_BASE / strn, y_extremo=np.array([ya, yb]) * strn / S_BASE)
    sol = sis.resolver(np.array([0, s_lt]), exponente=2.0)
    assert sol.convergio and sol.v[1] == pytest.approx(abs(v2), abs=1e-10)
    assert sol.s_fuentes[0] == pytest.approx(s_fuente, abs=1e-10)     # la tolerancia del punto fijo es 1e-10 en V
    # En vacío la fuente da las pérdidas en el hierro y la Q de magnetización de la T.
    vacio = sis.resolver(np.zeros(2))
    assert vacio.s_fuentes[0] == pytest.approx(np.conj(1 / (z1 + 1 / y_m)) * strn / S_BASE, abs=1e-10)
    assert vacio.perdidas_pu == pytest.approx(vacio.s_fuentes[0].real, abs=1e-10)


def test_115_rf7_c_carga_con_su_modelo_p_y_q_por_separado_y_su_escalado():
    """115:RF-7 (c) — P0 = plini·scale0·scalelf·scalezone (GeneralLoad ec. 4) y P y Q con sus propios términos (ec. 1 y 2);
    sin tipo, impedancia constante (p.2); sin la opción del ComLdf, potencia constante; las 1F no cuentan en equilibrado."""
    tipo = {'aP': 0.3, 'bP': 0.3, 'e_aP': 0, 'e_bP': 1, 'e_cP': 2, 'aQ': 0, 'bQ': 0, 'e_aQ': 0, 'e_bQ': 0, 'e_cQ': 2}
    carga = {'clase': 'ElmLod', 'id': 'L1', 'nodo': 1, 'plini': 3.0, 'qlini': 1.0, 'scale0': 1.2, 'scalezone': 0.9,
             'tipo': tipo}
    modelo, fuera = fl.terminos_de_cargas([carga], s_base_mva=S_BASE, considerar_tension=True, scalelf=1.1)
    assert not fuera
    p0, q0 = 3.0 * 1.2 * 1.1 * 0.9 / S_BASE, 1.0 * 1.2 * 1.1 * 0.9 / S_BASE
    z = complex(0.02, 0.03)
    sol = _dos_barras(z).resolver(np.zeros(2), carga=modelo)
    u = sol.v[1]
    esperado = p0 * (0.3 + 0.3 * u + 0.4 * u ** 2) + 1j * q0 * u ** 2
    assert sol.convergio and _recibe(sol, z) == pytest.approx(esperado, abs=1e-10)

    sin_tipo, _ = fl.terminos_de_cargas([{**carga, 'tipo': None}], s_base_mva=S_BASE, considerar_tension=True)
    assert set(sin_tipo.exponente) == {2.0}
    constante, _ = fl.terminos_de_cargas([carga], s_base_mva=S_BASE)
    assert constante.constante and np.sum(constante.s) == pytest.approx((3.0 + 1.0j) * 1.2 * 0.9 / S_BASE)

    una_fase = {**carga, 'id': 'L2', 'tipo': {**tipo, 'tecnologia': '1PH PH-E'}}
    modelo, fuera = fl.terminos_de_cargas([una_fase], s_base_mva=S_BASE)
    assert not len(modelo.s) and fuera[0]['id'] == 'L2' and 'equilibrado' in fuera[0]['motivo']
    assert len(fl.terminos_de_cargas([una_fase], s_base_mva=S_BASE, desequilibrado=True)[0].s) == 2

    # Con dependencia de la tensión, un motor externo dice que no y se resuelve con el Z-bus.
    zip_, _ = fl.terminos_de_cargas([carga], s_base_mva=S_BASE, considerar_tension=True, scalelf=1.1)
    sol_ext, nombre = mf.resolver_con(_dos_barras(z), np.zeros(2), 'newton', carga=zip_)
    assert nombre == 'zbus' and sol_ext.v[1] == pytest.approx(u, abs=1e-10)


def test_115_rf7_d_cargas_de_bt_y_mt_se_suman_o_se_dice_por_que_no():
    """115:RF-7 (d) — ElmLodlv (LVLoad ec. 15 a 21), ElmLodlvp repartida por lnepos (§2.1) y ElmLodmv = carga − generación
    (MVLoad §3.2); ninguna se pierde en silencio."""
    cargas = [
        {'clase': 'ElmLodlv', 'id': 'BT', 'nodo': 1, 'slini': 40.0, 'coslini': 0.9, 'NrCust': 20, 'UtilFactor': 0.5,
         'tipo': {'Smax': 5.0, 'ginf': 0.2, 'cosphi': 0.95}},
        {'clase': 'ElmLodmv', 'id': 'MT', 'nodo': 1, 'slini': 1.2, 'coslini': 0.9, 'sgini': 0.5, 'cosgini': 1.0},
        {'clase': 'ElmLodlvp', 'id': 'LINEA', 'nodo': 1, 'nodo_hasta': 2, 'lnepos': 30.0, 'slini': 10.0,
         'coslini': 1.0, 'tipo': {'Smax': 5.0, 'ginf': 0.2, 'cosphi': 0.95}},
        {'clase': 'ElmLodlv', 'id': 'SIN_TIPO', 'nodo': 2, 'slini': 8.0, 'coslini': 1.0},
        {'clase': 'ElmLodlv', 'id': 'ENERGIA', 'nodo': 2, 'iopt_inp': 3, 'elini': 5000.0},
        {'clase': 'ElmLodx', 'id': 'OTRA', 'nodo': 2},
    ]
    modelo, fuera = fl.terminos_de_cargas(cargas, s_base_mva=S_BASE)
    por_nodo = np.zeros(3, dtype=complex)
    np.add.at(por_nodo, modelo.nodo, modelo.s * S_BASE)
    s_media = 5.0 * 0.5 * 0.2 * 20                                       # ec. 15
    bt = complex(s_media * 0.95 + 40 * 0.9, s_media * math.sqrt(1 - 0.95 ** 2) + 40 * math.sqrt(1 - 0.9 ** 2)) / 1000
    mt = complex(1.2 * 0.9 - 0.5, 1.2 * math.sqrt(1 - 0.9 ** 2))
    assert por_nodo[1] == pytest.approx(bt + mt + 0.7 * 10.0 / 1000)
    assert por_nodo[2] == pytest.approx(0.3 * 10.0 / 1000)
    assert {f['id'] for f in fuera} == {'SIN_TIPO', 'ENERGIA', 'OTRA'}
    assert all(f['motivo'] for f in fuera)

    # Con los datos de BT del ComLdf, la de BT sin tipo se suma (LVLoad ec. 22 a 27).
    comando = {'Svar': 2.0, 'cosvar': 1.0, 'Sfix': 1.0, 'cosfix': 1.0}
    modelo, fuera = fl.terminos_de_cargas([{**cargas[3], 'NrCust': 4, 'UtilFactor': 0.5}], s_base_mva=S_BASE,
                                          comando_bt=comando)
    assert not fuera and np.sum(modelo.s) * S_BASE == pytest.approx((2.0 * 0.5 + 8.0 + 1.0) / 1000)


def test_115_rf7_e_banco_referido_a_su_tension_nominal():
    """115:RF-7 (e) — Bcap = Qcap/Ur² con Ur = ushnm (Shunt p.9-10) y Gp = Bcap·tandc (p.8): en una barra de 10 kV un
    banco de 10,5 kV da Qcap·(10/10,5)²·|V|², no Qcap."""
    s = fl.banco_s_1pu(0.45, 10.5, 10.0, tandc=0.002)
    assert s == pytest.approx(complex(0.002, -1.0) * 0.45 * (10.0 / 10.5) ** 2)
    assert fl.banco_s_1pu(0.45, 10.0, 10.0, tecnologia="3PH-'D'") == pytest.approx(-0.45j)
    with pytest.raises(ValueError, match='una o dos fases'):
        fl.banco_s_1pu(0.05, 10.0, 10.0, tecnologia='1PH PH-E')
    z = complex(0.02, 0.03)
    sol = _dos_barras(z, s_shunt=np.array([0, s / S_BASE])).resolver(np.zeros(2))
    assert sol.convergio and _recibe(sol, z) == pytest.approx(s / S_BASE * sol.v[1] ** 2, abs=1e-12)


def test_115_rf7_f_carga_de_la_rama_en_su_extremo_mas_cargado_y_monofasico_sin_raiz_de_tres():
    """115:RF-7 (f) — loading = max(|Ii|/Inom, |Ij|/Inom) (OverheadLineModels ec. 41; 2-W-Transformer §3.5.1) e
    Ir = Sr/Ur en el monofásico (2-W-Transformer_SinglePhase p.2)."""
    assert fl.corriente_nominal_transformador_ka(0.025, 10.0, monofasico=True) == pytest.approx(0.0025)
    assert fl.corriente_nominal_transformador_ka(0.025, 10.0) == pytest.approx(0.025 / (math.sqrt(3) * 10.0))
    assert fl.corriente_nominal_transformador_ka(0.025, 10.0, swer=True) == pytest.approx(0.025 / (10.0 / math.sqrt(3)))
    assert fl.corriente_nominal_transformador_ka(0.5, 10.0, ntnum=2, ratfac=1.1) == pytest.approx(
        0.5 / (math.sqrt(3) * 10.0) * 2.2)
    assert fl.corriente_nominal_linea_ka(0.2, nlnum=2, fline=0.9, imaxlim=0.15) == pytest.approx(0.3)

    zb, i_base = 10.0 ** 2 / S_BASE, S_BASE / (math.sqrt(3) * 10.0)
    z, y = fl.linea_pi(0.2, 0.1, 12.0, bline=110.0)
    zp, yp = z / zb, y * zb
    sis = _dos_barras(zp, y_extremo=np.array([yp / 2, yp / 2]))
    sol = sis.resolver(np.array([0, (0.8 + 0.1j) / S_BASE]))
    v2 = sol.v[1] * np.exp(1j * sol.theta[1])
    i_ini = abs((1 - v2) / zp + yp / 2)
    i_fin = abs((v2 - 1) / zp + v2 * yp / 2)
    assert i_ini != pytest.approx(i_fin, rel=1e-3)            # la capacidad hace distintas las dos corrientes
    inom = 0.08 / i_base
    por_rama = fl.carga_por_rama(['L', 'L'], sis.carga_de_ramas(sol, np.array([inom, inom])))
    assert por_rama['L'] == pytest.approx(100 * max(i_ini, i_fin) / inom, rel=1e-9)
    assert np.isnan(sis.carga_de_ramas(sol, np.zeros(2))).all()


def _red_con_tierra():
    """La red de ``_red`` con la capacidad de sus ramas, un banco, una relación distinta de 1 y cargas ZIP."""
    n, z = 30, complex(0.004, 0.003)
    pares = [(i, i + 1) for i in range(n - 1)] + [(5, 15)]
    a = np.array([p for par in pares for p in par], dtype=np.int64)
    b = np.array([q for p, q in pares for q in (q, p)], dtype=np.int64)
    ru, rw = np.ones(len(a)), np.ones(len(a))
    ru[0], rw[1] = 1.05, 1.05                                # la primera rama con relación 1,05 en la fuente
    fuente = np.zeros(n, dtype=bool)
    fuente[0] = True
    s_shunt = np.zeros(n, dtype=complex)
    s_shunt[20] = -0.015j
    sis = SistemaMallado(np.vstack([a, b]), np.full(len(a), z), fuente, np.ones(n), np.ones(n, dtype=bool), ru, rw,
                         s_shunt, np.full(len(a), 0.002j))
    return sis, np.full(n, 0.002 + 0.0005j)


@pytest.mark.parametrize('motor', ('anderson', *EXTERNOS))
def test_115_rf7_todos_los_motores_ven_lo_que_va_a_tierra(motor):
    """115:RF-7 (a, e) — la capacidad de las líneas, los bancos y las relaciones entran en todos los motores: dan lo del
    Z-bus. Antes Anderson y los externos no veían los bancos, y PGM y OpenDSS tampoco las relaciones."""
    _disponible(motor)
    sis, s = _red_con_tierra()
    ref = sis.resolver(s)
    sol = mf.MOTORES[motor](sis, s)
    assert sol.convergio
    assert sol.v == pytest.approx(ref.v, abs=1e-6)
    assert sol.s_fuentes == pytest.approx(ref.s_fuentes, abs=1e-6)


@pytest.fixture(scope='module')
def lector():
    from apoyo import cargar_herramienta

    return cargar_herramienta('digital_twin_snapshot_pf.py', 'digital_twin_snapshot_115', tools_en_path=True)


def _proyecto_techref():
    """El doble de DIgSILENT con lo que el TechRef usa: B' de las líneas, la rama magnetizante de los transformadores,
    un banco de 10,5 kV en una barra de 10 kV y cargas de MT y de BT."""
    import fake_pf

    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=2, bt=True, flujo=True)
    tipo_ln = next(o for o in app.proyecto.GetContents('*.TypLne', 1))
    tipo_ln.bline, tipo_ln.frnom = 110.0, 50.0
    tipo_tr = next(o for o in app.proyecto.GetContents('*.TypTr2', 1))
    tipo_tr.curmg, tipo_tr.pfe = 1.5, 0.3
    barras = {b.loc_name: b for b in app.proyecto.GetContents('*.ElmTerm', 1)}

    def conectar(obj, barra):
        cub = barras[barra].CreateObject('StaCubic', f'c_{obj.loc_name}')
        cub.obj_id = obj
        object.__setattr__(obj, 'bus1', cub)
        return obj

    red = barras['F1_B1'].GetParent()
    sh = conectar(red.CreateObject('ElmShnt', 'BC1'), 'F1_B1')
    sh.qcapn, sh.ncapa, sh.ushnm, sh.tandc, sh.ctech, sh.outserv = 0.45, 1.0, 10.5, 0.002, 2, 0
    mt = conectar(red.CreateObject('ElmLodmv', 'MT1'), 'F1_B2')
    mt.slini, mt.coslini, mt.sgini, mt.cosgini, mt.outserv = 1.2, 0.9, 0.5, 1.0, 0
    bt = conectar(red.CreateObject('ElmLodlv', 'BT_SIN_TIPO'), 'F1_B2')
    bt.slini, bt.coslini, bt.outserv = 40.0, 0.9, 0
    return app


def test_115_rf7_la_lectura_de_digsilent_trae_lo_del_techref(lector):
    """115:RF-7 (a, b, d, e) — el lector de DIgSILENT pasa al motor B' de las líneas (OverheadLineModels ec. 6 a 9), la
    rama magnetizante y xsc = √(zsc² − rsc²) del transformador (2-W-Transformer ec. 4 a 15), el banco referido a su ushnm
    (Shunt p.9-10) y las cargas de MT y BT, sumadas o dichas; hasta el 2026-12-03 no leía bline, curmg, pfe, ushnm ni
    ElmLodmv/ElmLodlv, y su demanda desaparecía sin aviso."""
    app = _proyecto_techref()
    g = lector.grafo(app, app.proyecto, lector.clave_pf(app.proyecto), ['F1'])
    lineas = [r for r in g['ramas'] if r['clase'] == 'ElmLne']
    _z, y = fl.linea_pi(0.5, 0.4, 1.0, bline=110.0)
    assert lineas and all(r.get('y_desde_s') == pytest.approx([y.real / 2, y.imag / 2]) == r.get('y_hasta_s')
                          for r in lineas)

    tr = next(r for r in g['ramas'] if r['clase'] == 'ElmTr2')
    z_base = 10.0 ** 2 / 0.1
    zsc, rsc = 0.045, 1.5 / 1000 / 0.1
    z, ya, yb = fl.transformador_pi(0.1, 4.5, 1.5, curmg=1.5, pfe=0.3)
    assert tr['x_ohm'] == pytest.approx(z.imag * z_base) and tr['r_ohm'] == pytest.approx(z.real * z_base)
    assert z.real == pytest.approx(rsc, rel=1e-3) and z.imag < zsc
    assert tr['y_desde_s'] == pytest.approx([(ya / z_base).real, (ya / z_base).imag])
    assert tr['y_hasta_s'] == pytest.approx([(yb / z_base).real, (yb / z_base).imag])

    nodos = {k.rsplit('\\', 1)[-1]: v for k, v in g['nodos'].items()}
    s = fl.banco_s_1pu(0.45, 10.5, 10.0, tandc=0.002, tecnologia="3PH-'YN'")
    assert nodos['F1_B1.ElmTerm']['banco_q_mvar'] == pytest.approx(-s.imag)
    assert nodos['F1_B1.ElmTerm']['banco_p_mw'] == pytest.approx(s.real)
    # ElmLodmv: carga − generación en el lado de MT (MVLoad §3.2); la ElmLod de la SED sigue en su barra de BT.
    assert nodos['F1_B2.ElmTerm']['carga_p_mw'] == pytest.approx(1.2 * 0.9 - 0.5)
    assert nodos['F1_B2.ElmTerm']['carga_q_mvar'] == pytest.approx(1.2 * math.sqrt(1 - 0.81))
    alcance = g['alcance_fisico']
    assert [i.rsplit('\\', 1)[-1] for i in alcance['no_representados']['ElmLodlv']] == ['BT_SIN_TIPO.ElmLodlv']
    assert 'sin tipo' in alcance['cargas_no_representadas'][0]['motivo']
    assert not {'sin susceptancia de línea', 'sin magnetización ni pérdidas en vacío de transformadores'} & set(
        alcance['aproximaciones'])


def test_115_rf7_el_oraculo_usa_lo_que_va_a_tierra_de_las_ramas_y_el_banco(lector):
    """115:RF-7 (a, b, e) — la muestra del oráculo lleva la media Y de cada extremo y lo del banco a su ushnm, y su flujo
    da lo mismo que el Z-bus con ``y_extremo``; al rehacer el grafo desde la muestra no se pierde ni se duplica nada."""
    from convertersmartgrid.adaptadores.digital_twin import muestra_radial, oraculo as orc

    app = _proyecto_techref()
    g = lector.grafo(app, app.proyecto, lector.clave_pf(app.proyecto), ['F1'])
    g['alcance_fisico']['no_representados'].pop('ElmLodlv', None)
    m = orc.muestra(g)
    ye = np.zeros(m.aristas.shape[1], dtype=complex)
    pos = {n: i for i, n in enumerate(m.ids)}
    k = 0
    for r in g['ramas']:
        if r['desde'] not in pos or r['hasta'] not in pos or not r.get('cerrada', True):
            continue
        _en_a, _en_b, z_base = muestra_radial._relaciones(r, 10 ** m.x[pos[r['desde']], 0], 10 ** m.x[pos[r['hasta']], 0])
        for campo in ('y_desde_s', 'y_hasta_s'):
            if r.get(campo):
                ye[k + (campo == 'y_hasta_s')] = complex(*r[campo]) * z_base
        k += 2
    banco = np.array([complex(g['nodos'][n].get('banco_p_mw') or 0.0, -(g['nodos'][n].get('banco_q_mvar') or 0.0))
                      for n in m.ids]) / orc.S_BASE
    assert np.count_nonzero(ye.imag > 0) and np.count_nonzero(ye.imag < 0) and np.any(banco.real > 0)
    ref =SistemaMallado(m.aristas, m.z, m.fuente, m.x[:, 4], m.alimentado, m.ru, m.rw, banco, ye).resolver(m.s_carga)
    sol = orc.sistema_de(m).resolver(m.s_carga)
    assert ref.convergio and sol.v == pytest.approx(ref.v, abs=1e-10)
    assert sol.s_fuentes == pytest.approx(ref.s_fuentes, abs=1e-10)
    otra = orc.muestra(orc._grafo_de_muestra(m))
    assert otra.s_carga == pytest.approx(m.s_carga) and otra.s_shunt == pytest.approx(m.s_shunt)


def test_115_rf7_la_diferencia_con_el_flujo_guardado_de_digsilent_no_crece():
    """115:RF-7 — el contraste del motor con el flujo de DIgSILENT guardado en la evidencia nativa (045:RF-11, 084:RF-21)
    no empeora: cada papel releído da un error medio de tensión no mayor que el que se escribió con la evidencia."""
    from apoyo import evidencia_nativa

    _g, _c, manifiesto, veredictos = evidencia_nativa('obras')
    escritos = manifiesto['veredictos']['045']['roles']
    comparados = 0
    for rol, r in veredictos['045']['roles'].items():
        antes = (escritos.get(rol) or {}).get('contraste') or {}
        if not antes.get('mae_v_pu'):
            continue
        assert r['contraste']['mae_v_pu'] <= antes['mae_v_pu'] + 1e-9, (rol, r['contraste'], antes)
        comparados += 1
    assert comparados


def test_115_rf7_anderson_con_el_modelo_de_carga():
    """115:RF-7 (c) — Anderson resuelve las cargas con su modelo de tensión como el Z-bus."""
    sis, _ = _red_con_tierra()
    tipo = {'aP': 0.5, 'bP': 0.2, 'e_aP': 0, 'e_bP': 1, 'e_cP': 2, 'aQ': 1.0, 'bQ': 0, 'e_aQ': 2, 'e_bQ': 0, 'e_cQ': 0}
    cargas = [{'clase': 'ElmLod', 'id': str(i), 'nodo': i, 'plini': 0.02, 'qlini': 0.005, 'tipo': tipo}
              for i in range(1, 30)]
    modelo, _ = fl.terminos_de_cargas(cargas, s_base_mva=S_BASE, considerar_tension=True)
    ref = sis.resolver(np.zeros(30), carga=modelo)
    sol, nombre = mf.resolver_con(sis, np.zeros(30), 'anderson', carga=modelo)
    assert nombre == 'anderson' and sol.convergio
    assert sol.v == pytest.approx(ref.v, abs=1e-8)
